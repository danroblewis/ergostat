"""The structure finder's vendored search (``library/templates/modelling/discover/run.py``, sdlab's kalman_lna) on a
case whose answer is known: two measured stocks, an inflow into the first and an outflow from the second declared
(the model's boundary), and a flow between them the model lacks. It runs only where the optional extra
``ergostat[discover]`` (numpy, scipy, numba) is installed, run as the finder runs it (ergostat's own interpreter,
nothing installed at runtime); elsewhere it is skipped, saying why."""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

import pytest

RUN = Path(__file__).resolve().parents[1] / "ergostat" / "library" / "templates" / "modelling" / "discover" / "run.py"


def _poisson(rng: random.Random, lam: float) -> int:
    floor, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= floor:
            return k
        k += 1


def case(n: int = 240, seed: int = 1) -> dict:
    """a fills at 3 a step; a → b at 0.1 a step of a (the flow the model lacks); b drains at 0.2 a step of b."""
    rng, a, b, A, B = random.Random(seed), 20.0, 10.0, [], []
    for _ in range(n):
        A.append(a)
        B.append(b)
        moved = min(a, _poisson(rng, 0.1 * a))
        a += _poisson(rng, 3.0) - moved
        b += moved - min(b, _poisson(rng, 0.2 * b))
    return {"stocks": [{"id": "a", "unit": "items"}, {"id": "b", "unit": "items"}],
            "run": {"t": list(range(n)), "levels": {"a": A, "b": B},
                    "boundary": {"a": {"in": ["estimate"]}, "b": {"out": ["estimate"]}}},
            "budget": 60}


def search(request: dict) -> dict:
    """The search as the finder runs it (``discovery.search``): ergostat's own interpreter, a process of its own."""
    from ergostat.numbers import discovery as dv
    if dv.missing():
        pytest.skip(f"the discover extra is not installed here (no {', '.join(dv.missing())}): uv sync --extra discover")
    assert dv.search_command()[:2] == [sys.executable, str(RUN)]
    return dv.search(request)


@pytest.mark.slow
def test_the_search_finds_the_flow_the_model_lacks():
    got = search(case())
    assert "error" not in got, got.get("error")
    between = [f for f in got["flows"] if f.get("from") and f.get("to")]
    assert [(f["from"], f["to"]) for f in between] == [("a", "b")]
    assert between[0]["rate"]["form"] == "proportional" and between[0]["rate"]["stock"] == "a"
    assert 0.07 < between[0]["rate"]["k"] < 0.13                        # the truth is 0.1
    outside = {(f.get("from"), f.get("to")) for f in got["flows"] if not (f.get("from") and f.get("to"))}
    assert outside == {(None, "a"), ("b", None)}                         # only where the boundary says
    assert got["hidden"] == []
    gain = next(g for g in got["gains"] if (g["from"], g["to"]) == ("a", "b"))
    assert gain["gain"] > 20                                             # far past a number's BIC price
    assert not any(u["persistent"] for u in got["unexplained"].values())


@pytest.mark.slow
def test_a_free_series_found_driving_a_stock():
    """b drains at 0.6 of a series no model part names (x: a latency, say); a second free series is noise. Given both
    as inputs and b's outflow side as estimate or measured, the search finds b's outflow reading x, not the noise."""
    rng, a, b, A, B, X, Y = random.Random(1), 20.0, 10.0, [], [], [], []
    for i in range(240):
        x = 4.0 + 3.0 * math.sin(i / 15.0) + rng.gauss(0, 0.3)
        A.append(a)
        B.append(b)
        X.append(x)
        Y.append(10 + rng.gauss(0, 1))
        moved = min(a, _poisson(rng, 0.1 * a))
        out = min(b, _poisson(rng, 0.6 * x))
        a += _poisson(rng, 3.0) - moved
        b += moved - out
    both = ["estimate", "measured"]
    got = search({"stocks": [{"id": "a", "unit": "items"}, {"id": "b", "unit": "items"}],
                  "run": {"t": list(range(240)), "levels": {"a": A, "b": B},
                          "boundary": {"a": {"in": both}, "b": {"out": both}}},
                  "inputs": {"x": X, "noise": Y}, "budget": 60})
    assert "error" not in got, got.get("error")
    reading = [g for g in got["gains"] if g["reads"]]
    assert [(g["from"], g["to"], g["reads"]) for g in reading] == [("b", None, ["x"])]
    assert reading[0]["gain"] > 20


@pytest.mark.slow
def test_too_little_record_is_said_not_guessed():
    got = search({**case(n=8), "budget": 20})
    assert "error" in got or not [f for f in got.get("flows") or [] if f.get("from") and f.get("to")]


def test_the_core_never_imports_the_extra():
    """numpy, scipy and numba are imported only under the vendored search's folder, which ergostat never imports."""
    import ast
    root = RUN.parents[4]
    found = []
    for f in sorted(root.rglob("*.py")):
        if RUN.parent in f.parents:
            continue
        for node in ast.walk(ast.parse(f.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else []
            found += [f"{f.relative_to(root)}: {n}" for n in names if n.split(".")[0] in ("numpy", "scipy", "numba")]
    assert found == []


def test_a_hidden_stock_is_said_from_the_flows_and_levels_when_the_search_leaves_its_list_empty():
    """kalman_lna's later stages (hidden_transit, rows.py) put a hidden stock on the flows and in ``inferred_levels``
    but not in ``hidden``; run.py reads it from those too (a plain A -> H -> B was answered with ``hidden: []``)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("discover_run", RUN)
    run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run)                                         # (its top imports only the standard library)
    flows = [{"from": None, "to": "a"}, {"from": "a", "to": "a~b"}, {"from": "a~b", "to": "b"},
             {"from": "b", "to": None, "rate": {"form": "linear", "terms": [{"stock": "x", "k": 1}]}}]
    assert run.hidden_of({"flows": flows, "inferred_levels": {"a~b": [0.0]}}, ["a", "b"], {"x": [1.0]}) == ["a~b"]
    assert run.hidden_of({"flows": flows, "hidden": ["a~b"]}, ["a", "b"], {}) == ["a~b"]
    assert run.hidden_of({"flows": flows[:1] + flows[3:]}, ["a", "b"], {"x": [1.0]}) == []


@pytest.mark.slow
def test_the_search_finds_a_stock_nobody_measures_between_two_that_are():
    """a → H → b with counting noise, H unmeasured (a delay of about 7 steps), a fed from outside, b drained: the
    answer names H in ``hidden`` with the flows through it (kalman_lna's own ``hidden`` is empty here: run.py reads it
    from the flows). Not every such record gives it: seed 1's reads as a move each way between a and b."""
    rng, a, h, b, A, B = random.Random(2), 100.0, 0.0, 0.0, [], []
    for t in range(240):
        into = _poisson(rng, 30.0 + (20.0 if 80 <= t < 140 else 0.0))
        ah, hb, bo = _poisson(rng, 0.25 * a), _poisson(rng, 0.15 * h), _poisson(rng, 0.3 * b)
        a, h, b = a + into - ah, h + ah - hb, b + hb - bo
        A.append(a)
        B.append(b)
    got = search({"stocks": [{"id": "a"}, {"id": "b"}],
                  "run": {"t": list(range(240)), "levels": {"a": A, "b": B},
                          "boundary": {"a": {"in": ["estimate"]}, "b": {"out": ["estimate"]}}}, "budget": 60})
    assert "error" not in got, got.get("error")
    assert len(got["hidden"]) == 1
    hid = got["hidden"][0]
    assert {(f.get("from"), f.get("to")) for f in got["flows"] if hid in (f.get("from"), f.get("to"))} == \
        {("a", hid), (hid, "b")}


def _run():
    """run.py loaded as a module, its vendored sdlab beside it on the path (numpy and the rest: the extra)."""
    import importlib.util
    from ergostat.numbers import discovery as dv
    if dv.missing():
        pytest.skip(f"the discover extra is not installed here (no {', '.join(dv.missing())}): uv sync --extra discover")
    spec = importlib.util.spec_from_file_location("discover_run", RUN)
    run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run)
    return run


def test_a_flow_held_at_a_limit_is_said_with_its_evidence():
    """A pool's connections in use follow the latency (ceil(latency x 1.5)) up to its 48, then are held there while the
    latency rises: the tracker's expression, read here as the search's answer gives it (stock names hold '-', so it is
    no Python), says the limit, where it binds (the 50-odd steps of the outage), that the latency is higher then, and
    what it gains on the stock it moves."""
    run = _run()
    rng, n = random.Random(1), 240
    lat = [2.0 + (60.0 * min(1.0, (i - 100) / 10) if 100 <= i < 160 else 0.0) + rng.gauss(0, 0.5) for i in range(n)]
    used, U = 5.0, []
    for i in range(n):
        U.append(used)
        target = min(48, math.ceil(max(lat[i], 0) * 1.5))
        used += max(0, target - used) - 0.3 * max(0, used - target) + rng.gauss(0, 0.3)
    flows = [{"from": None, "to": "conns-used", "rate": {"form": "expr",
                                                         "expr": "max(0, min(48.0, ceil(lat-ms / 0.6667)) - conns-used)"}},
             {"from": "conns-used", "to": None, "rate": {"form": "proportional", "stock": "conns-used", "k": 0.05}}]
    (got,) = run.limits(flows, [{"id": "conns-used"}], {"t": list(range(n)), "levels": {"conns-used": U}},
                        {"lat-ms": lat}, {})
    assert got["limit"] == 48.0 and got["reads"] == ["conns-used", "lat-ms"] and got["rises"] == ["lat-ms"]
    assert 40 <= got["bound"] <= 60 and got["points"] == n - 1 and got["gain"] > 10
    assert run.limits(flows[1:], [{"id": "conns-used"}], {"t": list(range(n)), "levels": {"conns-used": U}},
                      {"lat-ms": lat}, {}) == []                       # no expression: no limit
    value, read, (arms, which) = run.evaluate("min(1.0 * a-b, 2 * c)", {"a-b": [1, 5], "c": [3, 1]})
    assert list(value) == [1.0, 2.0] and read == ["a-b", "c"] and list(which) == [0, 1]
    assert run.evaluate("__import__('os').getcwd()", {"a": [1]}) is None     # only its names, min, max, ceil, abs
    assert run.evaluate("a.real", {"a": [1]}) is None and run.evaluate("min(a, zzz)", {"a": [1]}) is None


def test_a_driver_must_hold_where_it_moves_the_control_runs_p95_does_not():
    """The scoring run's two drivers (tests/fixtures/discovery_drivers.json, cut from its kept searches): in the control
    run, with nothing disturbed, api-requests-queued's inflow "driven by" the api's own p95 (gain 15.6, past BIC's
    price); in the outage run, api-connections-used's inflow driven by the database's read latency (gain 349). Asked to
    hold in each half of the window it moves in, the p95's size flips sign between the halves (an effect read as a
    cause), and it is not recorded; the latency does not move before the outage, and where it does the same flow gains
    far past the price: recorded."""
    from ergostat.numbers import discovery as dv
    run = _run()
    cases = json.loads((Path(__file__).parent / "fixtures" / "discovery_drivers.json").read_text())
    said = {}
    for name, c in cases.items():
        (row,) = [g for g in run.gains(c["flows"], c["stocks"], c["run"], c["inputs"]) if g["reads"]]
        x = {"what": "driver", "title": name, "gain": row["gain"], "halves": row["halves"], "ends": row["ends"]}
        said[name] = (row, dv.doubt(x, len(c["run"]["t"])))
    row, why = said["control"]
    assert row["gain"] > math.log(240) / 2                       # its gain alone would have recorded it
    assert why is not None and why.startswith("it does not hold: in the first half of the window, where it moves")
    assert [h["moves"] >= 0.25 for h in row["halves"]] == [True, True]        # it moves in both
    assert row["halves"][0]["k"] > 4 and row["halves"][1]["k"] < 0            # 15 times its size, then the other way
    row, why = said["outage"]
    assert why is None and row["halves"][0]["moves"] < 0.25 and row["halves"][1]["gain"] > 100


def test_a_flow_between_two_stocks_must_conserve():
    """b gains what a loses (a → b at 0.1 a step): each end gains on its own. c only moves with a (both rise and fall
    on one shared load, nothing passes between them): a flow a → c fits c's rises and hurts a, and is not recorded."""
    from ergostat.numbers import discovery as dv
    run = _run()
    rng, n = random.Random(4), 240
    a, b, c, A, B, C = 50.0, 10.0, 10.0, [], [], []
    for i in range(n):
        A.append(a)
        B.append(b)
        C.append(c)
        load = 6 + 4 * math.sin(i / 12)
        moved = 0.1 * a
        a += load - moved - 0.05 * a + rng.gauss(0, 0.5)
        b += moved - 0.3 * b + rng.gauss(0, 0.5)
        c += 0.5 * load - 0.2 * c + rng.gauss(0, 0.3)
    stocks = [{"id": s} for s in "abc"]
    lv = {"t": list(range(n)), "levels": {"a": A, "b": B, "c": C}}
    flows = [{"from": None, "to": "a", "rate": {"form": "constant", "value": 6.0}},
             {"from": "a", "to": None, "rate": {"form": "proportional", "stock": "a", "k": 0.05}},
             {"from": "b", "to": None, "rate": {"form": "proportional", "stock": "b", "k": 0.3}},
             {"from": "c", "to": None, "rate": {"form": "proportional", "stock": "c", "k": 0.2}}]
    real = {"from": "a", "to": "b", "rate": {"form": "proportional", "stock": "a", "k": 0.1}}
    false = {"from": "a", "to": "c", "rate": {"form": "proportional", "stock": "a", "k": 0.06}}

    def asked(found: list[dict], f: dict) -> str | None:        # f in an answer whose other flows are right
        (g,) = [g for g in run.gains([*found, f], stocks, lv, None) if (g["from"], g["to"]) == (f["from"], f["to"])]
        return dv.doubt({"what": "flow", "title": "", "gain": g["gain"], "ends": g["ends"]}, n)
    assert asked(flows, real) is None
    said = asked([*flows, real], false)
    assert said is not None and said.startswith("it does not conserve: a gains")


def test_a_counted_flow_given_as_an_input_side_is_not_told_apart():
    """Why ergostat keeps the flows the record counts to itself (``discovery.counted``, read by their mass balance) and
    does not give them to the search: kalman_lna's declared ``input`` side takes whichever input prices best, and its
    stock's own outflow's counts match its inflow's on average. Given a's counted inflow and outflow, it fixed a's
    inflow at exactly 1 x the outflow's counts and kept no outflow. A side that names its own input is an sdlab change
    (docs/research/discovery-scoring.md, section 9); when it comes, this test is turned round."""
    rng, a, A, ins, outs = random.Random(4), 20.0, [], [], []
    for _ in range(240):
        A.append(a)
        i, o = _poisson(rng, 3.0), min(a, _poisson(rng, 0.15 * a))
        a += i - o
        ins.append(i)
        outs.append(o)
    got = search({"stocks": [{"id": "a", "unit": "items"}], "budget": 60,
                  "run": {"t": list(range(240)), "levels": {"a": A},
                          "boundary": {"a": {"in": ["input"], "out": ["measured"]}}},
                  "inputs": {"flow.a-in": ins, "flow.a-out": outs}})
    assert "error" not in got, got.get("error")
    rates = {(f.get("from"), f.get("to")): f["rate"] for f in got["flows"]}
    assert rates[(None, "a")]["stock"] == "flow.a-out" and rates[(None, "a")]["k"] == 1.0    # its outflow, as inflow
    assert ("a", None) not in rates
