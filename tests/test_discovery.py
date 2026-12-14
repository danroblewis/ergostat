"""Structure discovery, ergostat's side (SPEC §12e, *Discovery*; ``numbers/discovery.py``), with a stand-in for the
search (no numpy, no AI: the vendored search itself is ``test_discovery_search.py``): the template's parts when
``discover: true`` and none without; the stock of new readings; the request (the stocks, the window, the model's
boundary, the free series chosen by how they move with the residuals); the block firing at the threshold and never
more often than its floor; what is found folded into the materialization, found again as the same item, and gone; the
improver's input carrying the standing findings; ``discovery:`` evidence checked; the stand-in improver proposing a
strong, stable flow."""

from __future__ import annotations

import io
import json
import math
import random
import sys
import textwrap
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.numbers import discovery as dv
from ergostat.store import Project

FAKE = r'''
import json, sys
req = json.load(sys.stdin)
with open(sys.argv[1], "w") as f:
    json.dump(req, f)
answer = json.load(open(sys.argv[2]))
print(json.dumps(answer))
'''

MODEL = """
name: disc
stocks:
  a:
    unit: items
    sensor:
      run: echo 1
      every: 10s
  b:
    unit: items
    sensor:
      run: echo 1
      every: 10s
flows:
  fill:
    to: a
  drain:
    from: b
uses:
  modelling:
    use: modelling
    with:
      discover: {on}
      discover-after: 30
      discover-points: 120
      discover-search: {python} {fake} {seen} {answer}
"""

N, W = 120, 10.0


def project(d: Path, on: bool = True) -> Project:
    d.mkdir(parents=True, exist_ok=True)
    (d / "fake.py").write_text(FAKE)
    (d / "answer.json").write_text(json.dumps(ANSWER))
    (d / "ergostat.yaml").write_text(textwrap.dedent(MODEL.format(
        on=str(on).lower(), python=sys.executable, fake=d / "fake.py", seen=d / "seen.json", answer=d / "answer.json")))
    m = mdl.load(d)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def readings(p: Project, now: float, n: int = N, free: bool = True) -> None:
    """a fills at 3 a step and passes 0.1 of itself to b, which drains at 0.2 of itself (the model lacks a → b);
    LATENCY (a sensor's free sample, under a name and labels of its own) moves b's residual (b drains faster while it
    is high); NOISE moves nothing. Returns the latency's readings."""
    rng, a, b, rows, free_rows, xs = random.Random(3), 20.0, 10.0, [], [], []
    for i in range(n):
        t = now - (n - i) * W + 1
        x = 4 + 3 * math.sin(i / 9.0)
        xs.append((t, x))
        rows += [("sensor/a.main", t, a), ("sensor/b.main", t, b)]
        free_rows += [(LATENCY_LABELS, t, x), (NOISE_LABELS, t, rng.gauss(10, 1))]
        moved = 0.1 * a + rng.gauss(0, 0.5)
        a += 3 - moved + rng.gauss(0, 0.5)
        b += moved - 0.2 * b - 0.6 * x + rng.gauss(0, 0.3)
    p.measurements.add_many(rows)
    if free:
        p.measurements.put(free_rows)
    return xs


LATENCY_LABELS = {"__name__": "rds_read_latency_ms", "db": "orders", "ergostat_sensor": "rds-feed"}
NOISE_LABELS = {"__name__": "cache_noise", "node": "n1", "ergostat_sensor": "cache-feed"}
LATENCY = 'rds_read_latency_ms{db="orders",ergostat_sensor="rds-feed"}'


ANSWER = {"strategy": "kalman_lna", "nll": 300.0, "lag": 0, "hidden": [],
          "flows": [{"from": None, "to": "a", "rate": {"form": "constant", "value": 3.0}},
                    {"from": "a", "to": "b", "rate": {"form": "proportional", "stock": "a", "k": 0.1}},
                    {"from": "b", "to": None, "rate": {"form": "linear", "c": 0, "terms": [{"stock": "free1", "k": 0.6}]}},
                    {"from": "b", "to": None, "rate": {"form": "proportional", "stock": "b", "k": 0.2}}],
          "gains": [{"from": "a", "to": "b", "reads": [], "gain": 120.0, "points": 119},
                    {"from": "b", "to": None, "reads": ["free1"], "gain": 40.0, "points": 119}],
          "unexplained": {"a": {"drift": 0.0, "wobble": 1.0, "persistent": False},
                          "b": {"drift": 0.5, "wobble": 0.2, "persistent": True}}}


def run_program(p: Project, monkeypatch, *args: str) -> int:
    from ergostat.library.run import modelling
    d = Path(p.model.path).parent
    monkeypatch.chdir(d)
    monkeypatch.setenv("ERGOSTAT_STATE_DIR", str(p.dir))
    monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
    blk = p.model.spec.blocks["structure-finder"]
    argv = __import__("shlex").split(blk.params["run"])
    return modelling.main(argv[argv.index("modelling") + 1:] if not args else list(args))


def test_off_by_default_and_its_parts_when_on(tmp_path):
    off = project(tmp_path / "off", on=False).model.spec
    assert "ergostat.discovery" not in off.items and "structure-finder" not in off.blocks and "new-readings" not in off.stocks
    spec = project(tmp_path / "on").model.spec
    assert dv.on(spec)
    assert str(spec.goals["structure-searched"].of) == "stock.new-readings" and spec.goals["structure-searched"].hold.value == 30
    b = spec.blocks["structure-finder"]
    assert b.type == "program" and b.every == 3600 and "--search" in b.params["run"] and "fake.py" in b.params["run"]
    assert set(spec.items["ergostat.discovery"].states) == {"found", "still-found", "gone"}
    assert {"readings-arrived", "readings-searched"} <= set(spec.flows)
    assert dv.stocks_of(spec) == ["a", "b"]                 # modelling's own stocks are not searched
    from ergostat.freemetrics import MARK
    assert dv.FREE_MARKER == MARK                            # free series: what a sensor writes with its mark
    from ergostat.cli.spec_cmds import discovery_line
    assert discovery_line(off).startswith("structure discovery: off")
    said = discovery_line(spec)
    assert "at most 4 of the model's stocks and 4 free series a search over the last 120 steps, after 30 new readings" in said
    assert "inferred" in said


def test_the_new_readings_since_the_last_search(tmp_path):
    p = project(tmp_path)
    now = time.time()
    readings(p, now)
    assert dv.new_readings(p, p.model.spec, 120, None, now) == 120          # never further back than the window
    assert 25 <= dv.new_readings(p, p.model.spec, 120, now - 300, now) <= 31   # 5 minutes at 10 s
    assert dv.new_readings(p, p.model.spec, 120, now, now) == 0


def test_the_request_the_stocks_the_boundary_and_the_free_series(tmp_path):
    p = project(tmp_path)
    now = time.time()
    req, info = dv.request(p, points=40, now=now)
    assert req is None and "read in" in info["why"]          # nothing read yet: said, not searched
    readings(p, now)
    p.measurements.put([({"__name__": "ergostat_events_total", "type": "x"}, now - 10 * i, float(i)) for i in range(N)])
    p.measurements.put([({"__name__": "ergostat_items", "kind": "ticket", "state": "open"}, now - 10 * i, 3.0)
                        for i in range(N)])   # (ergostat's own and an item metric: no free series)
    req, info = dv.request(p, points=N, now=now)
    assert info["stocks"] == ["b", "a"] or info["stocks"] == ["a", "b"]
    assert set(req["run"]["levels"]) == {"a", "b"} and len(req["run"]["t"]) == N
    both = ["estimate", "measured"]
    assert req["run"]["boundary"] == {"a": {"in": both}, "b": {"out": both}}   # only where the model has outside flows
    assert [x["series"] for x in info["free"].values()] == [LATENCY]           # the noise is past no band
    assert set(req["inputs"]) == {"free1"} and len(req["inputs"]["free1"]) == N
    assert info["free_said"].startswith("1 of 0 measured auxiliaries and 2 series no model part declares")
    req2, info2 = dv.request(p, points=N, free=0, now=now)
    assert "inputs" not in req2 and req2["run"]["boundary"]["a"] == {"in": ["estimate"]}


def test_a_series_a_sensors_query_reads_is_no_free_series(tmp_path):
    """A stock read as ``sum(m{service="checkout"})`` by a PromQL sensor: the series it reads are part of the model,
    never a free series (in the scoring run they came back as one, and checkout's stocks "drove" api's)."""
    from types import SimpleNamespace
    q = 'sum by (service) (rate(http_server_queued_requests{service="checkout",state!="x"}[5m])) + rds_read_latency_ms'
    spec = SimpleNamespace(sensors=lambda: [SimpleNamespace(query={"source": "promql", "promql": q})])
    got = dv.read_by_queries(spec)
    assert got["http_server_queued_requests"] == [{"service": "checkout"}] and got["rds_read_latency_ms"] == [{}]
    assert "sum" not in got and "rate" not in got
    p = project(tmp_path)
    (tmp_path / "ergostat.yaml").write_text((tmp_path / "ergostat.yaml").read_text().replace(
        "  b:\n    unit: items\n    sensor:\n      run: echo 1\n      every: 10s\n",
        "  b:\n    unit: items\n    sensor:\n      query: {source: promql, promql: 'sum(rds_read_latency_ms{db=\"orders\"})'}\n"
        "      every: 10s\n", 1))
    p = Project(mdl.load(tmp_path))
    skip = dv._not_free(p.model.spec)
    assert skip(LATENCY_LABELS) and not skip({**LATENCY_LABELS, "db": "users"}) and not skip(NOISE_LABELS)
    # (another part of the same quantity: the idle connections of the pool whose used ones are the stock)
    (tmp_path / "ergostat.yaml").write_text((tmp_path / "ergostat.yaml").read_text().replace(
        "sum(rds_read_latency_ms{db=\"orders\"})", "sum(db_client_connections_usage{service=\"api\",state=\"used\"})"))
    skip = dv._not_free(Project(mdl.load(tmp_path)).model.spec)
    pool = {"__name__": "db_client_connections_usage", "service": "api", "pool": "api-db", "ergostat_sensor": "w"}
    assert skip({**pool, "state": "idle"}) and skip({**pool, "state": "used"})
    assert not skip({**pool, "service": "search", "state": "spare"})


def test_with_no_free_series_it_searches_and_says_so_plainly(tmp_path, monkeypatch, capsys):
    """No measured auxiliary and nothing in the metrics store beyond what the model declares (no sensor writes
    samples of its own): the stocks are searched alone, and the block's log says there were none, and why."""
    p = project(tmp_path)
    now = time.time()
    readings(p, now, free=False)
    req, info = dv.request(p, points=N, now=now)
    assert req is not None and "inputs" not in req and req["run"]["boundary"]["a"] == {"in": ["estimate"]}
    assert info["free_said"].startswith("none: the model has no measured auxiliary, and the metrics store holds no "
                                        "series beyond what the model declares")
    assert run_program(p, monkeypatch) == 0
    assert "free series: none: the model has no measured auxiliary" in capsys.readouterr().err


def test_a_measured_auxiliary_is_offered_as_a_driver_too(tmp_path):
    """The model's own measured auxiliary (a load, a latency) is no stock: it is offered as an input, by its part's name."""
    p = project(tmp_path)
    (tmp_path / "ergostat.yaml").write_text((tmp_path / "ergostat.yaml").read_text().replace(
        "flows:", "auxiliaries:\n  latency:\n    unit: ms\n    sensor:\n      run: echo 1\n      every: 10s\nflows:", 1))
    p = Project(mdl.load(tmp_path))
    now = time.time()
    xs = readings(p, now)
    rows = [("sensor/latency.main", t, v) for t, v in xs]
    p.measurements.add_many(rows)
    req, info = dv.request(p, points=N, now=now)
    assert {x["name"] for x in info["free"].values()} == {"auxiliary.latency", LATENCY}
    found = dv.findings({**ANSWER, "flows": [{"from": "b", "to": None, "rate": {"form": "linear", "terms": [
        {"stock": a, "k": 0.6}]}} for a, x in info["free"].items() if x["name"] == "auxiliary.latency"]},
        info, p.model.spec)
    assert [(x["what"], x["about"]) for x in found if x["what"] == "driver"] == [("driver", ["stock.b", "auxiliary.latency"])]


def test_found_again_is_the_same_item_and_gone_when_not(tmp_path, monkeypatch):
    p = project(tmp_path)
    readings(p, time.time())
    assert run_program(p, monkeypatch) == 0
    sent = json.loads((tmp_path / "seen.json").read_text())
    assert sent["inputs"] and sent["run"]["boundary"]
    items = {i.fields["what"]: i for i in dv.standing(p)}
    assert set(items) == {"flow", "driver", "drift"}          # a → b, b's outflow with the latency, b's drift
    flow = items["flow"]
    assert flow.state == "found" and flow.fields["inferred"] is True and flow.fields["about"] == ["stock.a", "stock.b"]
    assert flow.fields["gain"] == 120.0 and flow.fields["rate"]["per_hour"] == pytest.approx(0.1 * 360)
    assert items["driver"].fields["series"] == [LATENCY]
    assert run_program(p, monkeypatch) == 0                   # found again: the same items, still found
    again = {i.fields["what"]: i for i in dv.standing(p)}
    assert again["flow"].id == flow.id and again["flow"].state == "still-found" and again["flow"].fields["runs"] == 2
    (tmp_path / "answer.json").write_text(json.dumps({**ANSWER, "flows": ANSWER["flows"][:1], "gains": [],
                                                      "unexplained": {}}))
    assert run_program(p, monkeypatch) == 0                   # not found by a search over its stocks: gone
    assert dv.standing(p) == []
    from ergostat.spec import items as its
    gone = its.one(p.events, p.model.spec, flow.id, "ergostat.discovery")
    assert gone.state == "gone"


def test_a_failed_search_records_nothing(tmp_path, monkeypatch):
    p = project(tmp_path)
    readings(p, time.time())
    (tmp_path / "answer.json").write_text(json.dumps({"error": "the search ran past its budget of 1 s"}))
    assert run_program(p, monkeypatch) == 1
    assert dv.standing(p) == [] and not p.events.query(n=None, type="discovery.*")


def test_the_block_fires_at_the_threshold_and_never_more_often_than_its_floor(tmp_path):
    from ergostat.spec.engine import Engine
    p = project(tmp_path)
    e = Engine(p, say=lambda s: None)
    started: list[str] = []
    e.start = lambda b, why, *a, **k: started.append(b.name) or True    # (what the engine would start, not started)
    name = "structure-finder"
    series = p.model.spec.stocks["new-readings"].sensors["main"].series
    try:
        p.measurements.add(series, 10.0)
        e.measure()
        e.evaluate(full=True)
        assert name not in started and e.status["structure-searched"] != "off"   # under discover-after: nothing new
        p.measurements.add(series, 45.0)
        e.began[name] = time.time() - 600                    # searched ten minutes ago: discover-every holds it
        e.measure()
        e.evaluate(full=True)
        assert e.status["structure-searched"] == "off" and name not in started
        e.began[name] = time.time() - 3601                   # past the floor: it runs
        e.evaluate(full=True)
        assert started.count(name) == 1
    finally:
        e.close()


def test_the_improvers_input_carries_them_and_discovery_evidence_is_checked(tmp_path, monkeypatch):
    from ergostat.numbers import improve as im
    from ergostat.spec.engine import Engine
    p = project(tmp_path)
    readings(p, time.time())
    assert run_program(p, monkeypatch) == 0
    e = Engine(p, say=lambda s: None)
    try:
        ctx = e.context(p.model.spec.blocks["improver"], "test")
    finally:
        e.close()
    got = {x["what"]: x for x in ctx["discovery"]}
    assert got["flow"]["id"].startswith("ergostat.discovery/") and got["flow"]["inferred"] is True
    assert [x["what"] for x in ctx["discovery"]][0] == "flow"   # strongest first
    ev = im.Evidence(p, p.model.spec)
    said = ev.check(f"discovery:{got['flow']['id']}")
    assert "inferred by the structure finder" in said and "a flow from a to b" in said
    assert ev.check({"discovery": got["flow"]["id"]}) == said
    with pytest.raises(im.ProposeError, match="no finding of the structure finder stands"):
        ev.check("discovery:ergostat.discovery/0000000000")
    assert ev.supports(f"discovery:{got['flow']['id']}", {"stock.a"}, set(), None) is None
    assert "does not touch" in ev.supports(f"discovery:{got['flow']['id']}", {"stock.zzz"}, set(), None)


def test_the_stand_in_improver_proposes_a_strong_stable_flow(tmp_path, monkeypatch, capsys):
    from ergostat.library.run import standin
    p = project(tmp_path)
    monkeypatch.chdir(tmp_path)
    x = {"id": "ergostat.discovery/abc", "what": "flow", "about": ["stock.a", "stock.b"], "gain": 120.0, "runs": 3,
         "window": {"steps": 120}, "rate": {"per_hour": 36.0}, "says": "a flow from a to b the model lacks"}
    assert dv.strong(x) and not dv.strong({**x, "runs": 2}) and not dv.strong({**x, "gain": 4 * math.log(120) - 1})
    assert standin._from_discovery("review the model\n" + json.dumps({"discovery": [x, {**x, "runs": 1}]})) == 1
    line = json.loads(capsys.readouterr().out.strip())["propose"]
    assert line["kind"] == "structure" and line["reasons"][0]["evidence"] == "discovery:ergostat.discovery/abc"
    assert line["edit"][0] == {"add": "flows", "name": "a-to-b", "file": "ergostat.yaml",
                               "set": {"from": "a", "to": "b", "equation": "stock.a * share-a-to-b",
                                       "description": line["edit"][0]["set"]["description"]}}
    assert line["edit"][1]["set"]["value"] == 36.0 and line["edit"][1]["set"]["estimate"] is True
    assert dv.proposal({**x, "about": ["stock.a", "stock.b"]}, p.model.spec) is not None


def test_without_the_discover_extra_it_says_so_and_installs_nothing(tmp_path, monkeypatch, capsys):
    """The vendored search needs the optional extra ergostat[discover]; without it the finder does not run: check and
    the block's run say plainly how to install it, and no process is started (nothing is installed or fetched)."""
    from ergostat.cli.spec_cmds import discovery_line
    p = project(tmp_path)
    (tmp_path / "ergostat.yaml").write_text("\n".join(x for x in (tmp_path / "ergostat.yaml").read_text().splitlines()
                                                      if "discover-search" not in x) + "\n")
    p = Project(mdl.load(tmp_path))
    readings(p, time.time())
    monkeypatch.setattr(dv, "missing", lambda: ["numpy", "scipy", "numba"])
    started = []
    monkeypatch.setattr(dv.subprocess, "run", lambda *a, **k: started.append(a) or pytest.fail("a process was started"))
    monkeypatch.setattr(dv.subprocess, "Popen", lambda *a, **k: started.append(a) or pytest.fail("a process was started"))
    said = "discover: true needs the discover extra: uv tool install 'ergostat[discover]'"
    assert discovery_line(p.model.spec).startswith(f"structure discovery: not running: {said}")
    assert run_program(p, monkeypatch) == 1
    assert said in capsys.readouterr().err
    assert dv.search({"stocks": [], "run": {"t": [], "levels": {}}})["error"].startswith(said)
    assert started == [] and not p.events.query(n=None, type="ergostat.discovery.*")
    assert dv.search_command()[0] == sys.executable          # ergostat's own interpreter, never uv run or pip


def test_a_relationship_that_explains_nothing_is_no_finding(tmp_path):
    """The measured run on aws-sim found three stocks' inflows "moving with" a free series at a gain of 0.0: a flow or a
    driver whose gain is under BIC's price of its one number (ln n / 2) is not recorded."""
    p = project(tmp_path)
    info = {"stocks": ["a", "b"], "width": W, "since": 0, "until": 1, "points": N, "steps": 56,
            "free": {"free1": {"name": LATENCY}}}
    weak = {**ANSWER, "gains": [{"from": "a", "to": "b", "reads": [], "gain": 1.9},
                                {"from": "b", "to": None, "reads": ["free1"], "gain": 0.0}]}
    assert {x["what"] for x in dv.findings(weak, info, p.model.spec)} == {"drift"}    # ln 56 / 2 = 2.01
    assert {x["what"] for x in dv.findings(ANSWER, info, p.model.spec)} == {"flow", "driver", "drift"}


HIDDEN = {**ANSWER, "hidden": ["a~b"],
          "flows": [*ANSWER["flows"], {"from": "a", "to": "a~b", "rate": {"form": "proportional", "stock": "a", "k": 0.1}},
                    {"from": "a~b", "to": "b", "rate": {"form": "proportional", "stock": "a~b", "k": 0.25}}],
          "kalman": {"trace": ["hidden a~b (gain, delay 4.0): BIC gain 30.0"]}}


def test_drawn_inferred_on_the_dynamics_view_and_never_a_copy(tmp_path, monkeypatch):
    """A standing flow is drawn as the residual is (a dashed pipe, a hollow bow tie: inferred), a hidden stock a box
    with a dashed outline; once the model has what one says, by structure and under any name (the sessions-running-2
    case: one chain drafted again under new names), it is neither drawn, nor given to the improver, nor cited."""
    from ergostat import graph, state
    from ergostat.numbers import improve as im
    p = project(tmp_path)
    readings(p, time.time())
    assert run_program(p, monkeypatch) == 0
    info = {"stocks": ["a", "b"], "width": W, "since": 0, "until": 1, "points": N, "steps": N}
    dv.record(p, dv.findings(HIDDEN, info, p.model.spec), info, run="r2")
    drawn = {x["what"]: x for x in dv.drawable(p)}
    assert set(drawn) == {"flow", "hidden"}
    g = graph.control(p.model, state.snapshot(p), graph.select(p.model))
    mine = [n for n in g["nodes"] if n.get("discovery")]
    flow = next(n for n in mine if n["id"] == f"discovery:{drawn['flow']['id']}")
    assert flow["kind"] == "valve" and flow["inferred"] and "found by 2 searches" in flow["how"]
    box = next(n for n in mine if n["kind"] == "stock")
    assert box["inferred"] and box["label"] == "a → ? → b"
    ours = [e for e in g["edges"] if e.get("discovery")]
    assert len(ours) == 6 and all(e["inferred"] for e in ours)
    ids = {x["what"]: x["id"] for x in dv.for_improver(p)}
    # the model now has both, written under other names (as the chain drafter once wrote sessions-running-2)
    text = (tmp_path / "ergostat.yaml").read_text()
    text = text.replace("flows:\n", "flows:\n  a-onward-2: {from: a, to: b}\n"
                        "  into-sessions-running-2: {from: a, to: sessions-running-2}\n"
                        "  out-of-sessions-running-2: {from: sessions-running-2, to: b}\n", 1)
    text = text.replace("stocks:\n", "stocks:\n  sessions-running-2: {unit: items}\n", 1)
    (tmp_path / "ergostat.yaml").write_text(text)
    p = Project(mdl.load(tmp_path))
    assert dv.duplicate(dv.cited(p, ids["flow"]).fields, p.model.spec) == "flow.a-onward-2"
    assert dv.duplicate(dv.cited(p, ids["hidden"]).fields, p.model.spec) == "stock.sessions-running-2"
    assert dv.drawable(p) == [] and {x["what"] for x in dv.for_improver(p)} == {"drift"}
    assert not [n for n in graph.control(p.model, state.snapshot(p), graph.select(p.model))["nodes"] if n.get("discovery")]
    with pytest.raises(im.ProposeError, match=r"a copy: the model already has what it says \(flow.a-onward-2\)"):
        im.Evidence(p, p.model.spec).check(f"discovery:{ids['flow']}")
    assert "flow" not in {x["what"] for x in dv.findings(ANSWER, info, p.model.spec)}   # found again: no finding


def test_a_hidden_stock_named_otherwise_is_found_between_the_stocks_its_flows_join(tmp_path):
    """A hidden stock whose name is not ``a~b`` (kalman_lna's later stages name their own) is still found: its ends are
    the searched stocks its flows join (docs/research/discovery-scoring.md)."""
    p = project(tmp_path)
    info = {"stocks": ["a", "b"], "width": W, "since": 0, "until": 1, "points": N, "steps": N}
    other = {**ANSWER, "hidden": ["H1"],
             "flows": [*ANSWER["flows"], {"from": "a", "to": "H1", "rate": {"form": "proportional", "stock": "a", "k": 0.1}},
                       {"from": "H1", "to": "b", "rate": {"form": "proportional", "stock": "H1", "k": 0.25}}]}
    hid = [x for x in dv.findings(other, info, p.model.spec) if x["what"] == "hidden"]
    assert [(x["about"], x["delay_s"]) for x in hid] == [(["stock.a", "stock.b"], 40.0)]     # 10 s / 0.25
    alone = {**other, "flows": [f for f in other["flows"] if f.get("to") != "H1"]}          # fed from outside: no ends
    assert not [x for x in dv.findings(alone, info, p.model.spec) if x["what"] == "hidden"]


SYSTEMS = """
name: shop
systems:
  shop: {{description: the shop}}
  api: {{description: the api service, within: shop}}
  checkout: {{description: the checkout service, within: shop}}
stocks:
  a: {{unit: items, system: api, sensor: {{run: echo 1, every: 10s}}}}
  b: {{unit: items, system: api, sensor: {{run: echo 1, every: 10s}}}}
  c: {{unit: items, system: checkout, sensor: {{run: echo 1, every: 10s}}}}
  d: {{unit: items, system: checkout, sensor: {{run: echo 1, every: 10s}}}}
  e: {{unit: items, system: shop, sensor: {{run: echo 1, every: 10s}}}}
flows:
  fill: {{to: a, system: api}}
  handed-over: {{from: b, to: c}}
  drain: {{from: d, system: checkout}}
uses:
  modelling:
    use: modelling
    with:
      discover: true
      discover-points: 120
      discover-search: {python} {fake} {seen} {answer}
"""


def test_each_system_is_searched_on_its_own_leaves_first_within_the_budget(tmp_path, monkeypatch):
    """Two services that only move together on shared load are never searched together, so never paired as a flow
    between them: each system's stocks are a search of their own (at most four: kalman_lna's filter runs), the leaves
    (api, checkout) before the system they are within (shop); a crossing the model declares (b → c) is an outside side
    of each. One run makes them in turn within its budget; what the budget leaves is the next run's first."""
    from ergostat.library.run import modelling
    (tmp_path / "fake.py").write_text(FAKE)
    (tmp_path / "answer.json").write_text(json.dumps({**ANSWER, "flows": [], "gains": [], "unexplained": {}}))
    (tmp_path / "ergostat.yaml").write_text(SYSTEMS.format(python=sys.executable, fake=tmp_path / "fake.py",
                                                           seen=tmp_path / "seen.json", answer=tmp_path / "answer.json"))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    p = Project(m)
    now = time.time()
    p.measurements.add_many([(f"sensor/{s}.main", now - (N - i) * W + 1, 10.0 + (i * (j + 1)) % 7)
                             for i in range(N) for j, s in enumerate("abcde")])
    assert dv.groups(p.model.spec, ["e", "d", "c", "b", "a"]) == [("api", ["b", "a"]), ("checkout", ["d", "c"]),
                                                                   ("shop", ["e"])]
    todo, why = dv.searches(p, points=N, now=now)
    assert why == [] and [(i["system"], sorted(i["stocks"])) for _, i in todo] == \
        [("api", ["a", "b"]), ("checkout", ["c", "d"]), ("shop", ["e"])]
    bounds = {i["system"]: r["run"]["boundary"] for r, i in todo}
    assert bounds["api"] == {"a": {"in": ["estimate"]}, "b": {"out": ["estimate"]}}       # b → c crosses: outside
    assert bounds["checkout"] == {"c": {"in": ["estimate"]}, "d": {"out": ["estimate"]}}
    assert [sorted(i["stocks"]) for _, i in dv.searches(p, points=N, most=1, now=now)[0]] == \
        [["a"], ["b"], ["c"], ["d"], ["e"]]

    clock, sent = [now], []

    def search(req, cmd=None):                 # each search takes 60 s of the run's 100
        sent.append((sorted(req["run"]["levels"]), req["budget"]))
        clock[0] += 60
        return {**ANSWER, "flows": [], "gains": [], "unexplained": {}}
    monkeypatch.setattr(dv, "search", search)
    monkeypatch.setattr(dv, "missing", lambda: [])   # the search is the fake above: the extra is not needed here
    monkeypatch.setattr(modelling, "now", lambda: clock[0])
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ERGOSTAT_STATE_DIR", str(p.dir))
    monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
    assert modelling.main(["discover", "--points", str(N), "--budget", "100"]) == 0
    assert sent == [(["a", "b"], 100.0), (["c", "d"], 40.0)]          # the third waits: under a quarter is left
    sent.clear()
    monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
    assert modelling.main(["discover", "--points", str(N), "--budget", "100"]) == 0
    assert sent == [(["e"], 100.0), (["a", "b"], 40.0)]               # taken up where the last run stopped


def test_a_flow_that_does_not_conserve_or_a_driver_that_does_not_hold_is_not_recorded(tmp_path, monkeypatch, capsys):
    """Beyond its gain: a flow between two stocks conserves (each gains on its own), a driver holds in each half of the
    window it moves in (the control run's queued requests "driven by" their own p95: 15 times its size in one half, the
    other way in the other). What fails is not recorded, and the block's log says which and why."""
    p = project(tmp_path)
    info = {"stocks": ["a", "b"], "width": W, "since": 0, "until": 1, "points": N, "steps": N,
            "free": {"free1": {"name": LATENCY}}}
    good = {**ANSWER, "gains": [
        {"from": "a", "to": "b", "reads": [], "gain": 120.0, "ends": {"a": 50.0, "b": 70.0}},
        {"from": "b", "to": None, "reads": ["free1"], "gain": 40.0, "ends": {"b": 40.0},
         "halves": [{"moves": 0.0, "k": None, "gain": 0.0, "points": 59}, {"moves": 1.4, "k": 1.0, "gain": 38.0, "points": 60}]}]}
    assert {x["what"] for x in dv.findings(good, info, p.model.spec)} == {"flow", "driver", "drift"}
    bad = {**good, "gains": [
        {**good["gains"][0], "ends": {"a": -26.5, "b": 183.0}},
        {**good["gains"][1], "halves": [{"moves": 1.5, "k": 14.9, "gain": 4.6, "points": 59},
                                        {"moves": 0.37, "k": -17.1, "gain": 4.7, "points": 60}]}]}
    why: list[str] = []
    assert {x["what"] for x in dv.findings(bad, info, p.model.spec, why=why)} == {"drift"}
    assert why == ["a → b: it does not conserve: a gains -26.5 on its own (under 2.39): what one loses the other does "
                   "not gain",
                   f"b outflow ← {LATENCY}: it does not hold: in the first half of the window, where it moves, its size "
                   f"refitted is 14.9 times the size found and it gains 4.6"]
    readings(p, time.time())
    (tmp_path / "answer.json").write_text(json.dumps(bad))
    assert run_program(p, monkeypatch) == 0
    log = capsys.readouterr().err
    assert "1 found (1 new, 0 again, 0 gone); not recorded: a → b: it does not conserve" in log


POOL = {**ANSWER, "flows": [{"from": None, "to": "a", "id": "capmin0", "rate": {
            "form": "expr", "expr": "max(0, min(48.0, ceil(free1 / 2.39)) - a)"}}],
        "gains": [], "unexplained": {},
        "limits": [{"from": None, "to": "a", "expr": "max(0, min(48.0, ceil(free1 / 2.39)) - a)", "reads": ["a", "free1"],
                    "limit": 48.0, "binds": 0.21, "bound": 50, "points": 239, "rises": ["free1"], "gain": 40.0,
                    "ends": {"a": 40.0}}]}


def test_a_flow_held_at_a_limit_is_a_finding_of_its_own(tmp_path):
    """kalman_lna writes a capacity it finds as an expression (connections in use held at a pool's 48 while latency
    rises); ergostat read a flow's inputs from its terms only, so it read nothing and was dropped. Now it is a finding of
    its own kind, ``limit``, with its evidence, which the improver reads and may cite; one that never binds is none,
    nor one the model already holds at a MIN."""
    from ergostat.numbers import improve as im
    p = project(tmp_path)
    info = {"stocks": ["a", "b"], "width": W, "since": 0, "until": 1, "points": N, "steps": N,
            "free": {"free1": {"name": LATENCY}}}
    got = dv.findings(POOL, info, p.model.spec)
    assert [x["what"] for x in got] == ["limit"]                   # (not a flow, nor a driver reading nothing)
    x = got[0]
    assert x["about"] == ["stock.a"] and x["title"] == "a held at a limit" and x["series"] == [LATENCY]
    assert x["limit"] == 48.0 and x["binds"] == 0.21 and x["rises"] == [LATENCY]
    assert x["expression"] == f"max(0, min(48.0, ceil({LATENCY} / 2.39)) - a)"
    assert x["says"].startswith(f"a's inflow is held at a limit of 48 while {LATENCY} rises: it binds on 50 of 239 steps")
    never = {**POOL, "limits": [{**POOL["limits"][0], "binds": 0.0, "bound": 0}]}
    assert dv.findings(never, info, p.model.spec) == []
    weak = {**POOL, "limits": [{**POOL["limits"][0], "gain": 0.5}]}
    assert dv.findings(weak, info, p.model.spec) == []
    dv.record(p, got, info, run="r1")
    (iid,) = [i["id"] for i in dv.for_improver(p) if i["what"] == "limit"]
    assert dv.for_improver(p)[0]["limit"] == 48.0
    assert "a's inflow is held at a limit of 48" in im.Evidence(p, p.model.spec).check(f"discovery:{iid}")
    text = (tmp_path / "ergostat.yaml").read_text().replace("  fill:\n    to: a\n",
                                                            "  fill:\n    to: a\n    equation: MIN(48, 3)\n", 1)
    (tmp_path / "ergostat.yaml").write_text(text)
    p = Project(mdl.load(tmp_path))
    assert dv.duplicate(dv.cited(p, iid).fields, p.model.spec) == "flow.fill"
    assert dv.findings(POOL, info, p.model.spec) == []


COUNTED = """
name: jobs
materializations:
  job:
    query: key.startswith('job/')
    fields:
      state:
        values: [a, h, b, gone]
    events:
      arrived:
        when: type == 'job.arrived'
        state: set('a')
      sent:
        when: type == 'job.sent'
        state: set('h')
      received:
        when: type == 'job.received'
        state: set('b')
      done:
        when: type == 'job.done'
        state: set('gone')
stocks:
  a: {{unit: jobs, sensor: {{run: echo 1, every: 10s}}}}
  b: {{unit: jobs, sensor: {{run: echo 1, every: 10s}}}}
flows:
  a-in: {{to: a, sensor: {{materialization: job, entering: a}}}}
  a-out: {{from: a, sensor: {{materialization: job, leaving: a}}}}
  b-in: {{to: b, sensor: {{materialization: job, entering: b}}}}
  b-out: {{from: b, sensor: {{materialization: job, entering: gone}}}}
uses:
  modelling:
    use: modelling
    with:
      discover: true
      discover-points: 120
      discover-search: {python} {fake} {seen} {answer}
"""


def test_counted_flows_are_given_as_data_and_their_balance_finds_the_stock_nobody_measures(tmp_path):
    """Events as evidence (docs/research/discovery-scoring.md, section 9): jobs arrive in a, are sent on to h, which no
    part of the model counts, are received in b and leave. The model reads a's and b's levels, and counts all four of
    their flows from the item index. Their mass balance finds the stock between a and b: what a sends out less what b
    receives, which b's arrivals follow, its level that running difference (exact up to its start). The search is not
    given them (test_discovery_search.py, ``test_a_counted_flow_given_as_an_input_side_is_not_told_apart``)."""
    d = tmp_path / "jobs"
    d.mkdir()
    (d / "fake.py").write_text(FAKE)
    (d / "answer.json").write_text(json.dumps({"strategy": "kalman_lna", "flows": [], "hidden": []}))
    (d / "ergostat.yaml").write_text(textwrap.dedent(COUNTED.format(
        python=sys.executable, fake=d / "fake.py", seen=d / "seen.json", answer=d / "answer.json")))
    m = mdl.load(d)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    p = Project(m)
    now = time.time()
    rng = random.Random(5)
    at, rows, true_h, k = {"a": [], "h": [], "b": []}, [], [], 0
    for i in range(N):
        t0 = now - (N - i) * W + 1
        for _ in range(rng.choice((2, 3, 3, 4))):              # arrivals into a
            p.events.add("job.arrived", item=f"job/{k}", at=t0 + rng.random())
            at["a"].append(f"job/{k}")
            k += 1
        for src, typ, dst, share in (("b", "job.done", None, 0.3), ("h", "job.received", "b", 0.15),
                                     ("a", "job.sent", "h", 0.2)):
            go = [x for x in at[src] if rng.random() < share]
            for x in go:
                p.events.add(typ, item=x, at=t0 + 2 + rng.random() * 6)
                at[src].remove(x)
                if dst:
                    at[dst].append(x)
        rows += [("sensor/a.main", t0 + 8.5, float(len(at["a"]))), ("sensor/b.main", t0 + 8.5, float(len(at["b"])))]
        true_h.append(len(at["h"]))
    p.measurements.add_many(rows)
    req, info = dv.request(p, points=N, free=0, now=now + 1)
    est = ["estimate"]                                 # (not given to the search: it cannot tell its inputs apart)
    assert req["run"]["boundary"] == {"a": {"in": est, "out": est}, "b": {"in": est, "out": est}} and "inputs" not in req
    assert set(info["counted"]) == {"a-in", "a-out", "b-in", "b-out"}
    assert info["counted"]["a-out"]["side"] == "out" and "leaving a" in info["counted"]["a-out"]["how"]
    (bal,) = info["balances"]                                     # (b's leavers and a's arrivals: no stock between)
    assert (bal["a"], bal["b"], bal["out"], bal["in"]) == ("a", "b", "a-out", "b-in")
    lv, mean = bal["level"], sum(true_h) / N                      # its movement exact, its start estimated
    assert abs((lv["last"] - lv["mean"]) - (true_h[-1] - mean)) < 0.5 and abs(lv["mean"] - mean) <= 3
    assert 30 <= bal["delay_s"] <= 140                                            # 10 s / 0.15, about 67
    found = dv.findings({"strategy": "kalman_lna", "flows": [], "hidden": []}, info, p.model.spec)
    (x,) = [f for f in found if f["what"] == "hidden"]
    assert x["about"] == ["stock.a", "stock.b"] and x["how"] == "counted" and x["flows"] == ["flow.a-out", "flow.b-in"]
    assert "a stock nobody measures between a and b" in x["says"]
