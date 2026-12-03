"""A system's Overview: ergostat's own subsystems (a library template marked ``internal: true``: modelling, upkeep) left
out of its reduced diagrams and drawn whole on their own Overview; what its work costs (GET /api/costs: AI spend, CPU,
memory, an internal subsystem as its own line); and its flows' rates as lines over regular buckets."""

from __future__ import annotations

import json
import textwrap
import time
import urllib.request
from pathlib import Path

from ergostat import model as mdl
from ergostat import web
from ergostat.costs.overview import costs
from ergostat.fold import internal_below, upkeep
from ergostat.library import templates as tp
from ergostat.series import held_between
from ergostat.store import Project

CHIRP = """\
name: chirp
systems:
  tasks:
    description: the tasks, as stocks and flows
stocks:
  tasks-open: {unit: tasks, system: tasks}
  tasks-doing: {unit: tasks, system: tasks}
flows:
  tasks-arrived: {to: tasks-open, system: tasks}
  tasks-open-to-doing: {from: tasks-open, to: tasks-doing, system: tasks, driven-by: +stock.tasks-open}
goals:
  tasks-open-few: {stock: tasks-open, hold: "<= 5", system: tasks}
uses:
  modelling:
    use: modelling
"""


def project(d: Path) -> Project:
    d.mkdir(parents=True, exist_ok=True)
    (d / "ergostat.yaml").write_text(textwrap.dedent(CHIRP))
    m = mdl.load(d)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def test_ergostats_own_templates_are_marked_internal_in_their_yaml():
    got = [tp.read(f, True) for f in sorted(Path(tp.HERE).glob("*/template.yaml"))]
    assert {t.name for t in got if t.internal} == {"modelling", "modelling2", "modelling_active", "modelling_adaboost", "modelling_annealing", "modelling_crossentropy", "modelling_genetic", "modelling_halving", "modelling_least_squares", "modelling_random_forest", "modelling_perceptron", "modelling_passive_aggressive", "modelling_evolution_strategies", "modelling_adaptive_gain", "modelling_kalman", "upkeep", "modelling_perceptron", "modelling_passive_aggressive"} | {"modelling_evolution_strategies", "modelling_adaptive_gain"} | {"modelling_knn", "modelling_lvq", "modelling_nearest_centroid"} | {"modelling_oneplusone"} | {"modelling_naive_bayes", "modelling_lda"} | {"modelling_gradient", "modelling_spsa", "modelling_kiefer_wolfowitz"} | {"modelling3"}
    assert not tp.read(Path(tp.HERE) / "modelling" / "template.yaml", False).internal   # only ergostat's own may say so


def test_an_overview_leaves_ergostats_own_out_and_its_own_overview_draws_it(tmp_path):
    p = project(tmp_path / "chirp")
    spec = p.model.spec
    assert upkeep(spec, "modelling") and not upkeep(spec, "tasks")
    assert internal_below(spec, None) == {"modelling"} and internal_below(spec, "modelling") == set()
    server, url = web.serve(p, 0)
    try:
        def graph(q: str) -> dict:
            return json.loads(urllib.request.urlopen(f"{url}/api/graph?{q}").read())
        for view in ("dynamics", "blocks"):
            whole = graph(f"view={view}")
            assert any("modelling" in n["id"] for n in whole["nodes"]), view          # drawn on the Diagrams page
            hidden = graph(f"view={view}&internal=hide")
            assert not any("modelling" in n["id"] for n in hidden["nodes"]), view
            assert any("tasks-open" in n["id"] for n in hidden["nodes"]), view
            assert set(hidden["loops"]) == {"tasks-open-few"}, (view, hidden["loops"])
        own = graph("view=dynamics&system=modelling&internal=hide")              # its own Overview: all of it
        assert any(n["id"] == "stock:model-error" for n in own["nodes"])
    finally:
        server.shutdown()
        server.server_close()


def test_a_systems_costs_draw_its_internal_subsystem_as_its_own_line(tmp_path):
    p = project(tmp_path / "chirp")
    now = time.time()
    for i, (block, usd, cpu, mem) in enumerate((("improver", 0.10, 2.0, 200e6), ("fixer", None, 1.0, 50e6),
                                                ("gone", 0.05, 0.5, 10e6))):
        p.events.add("agent.ran", item=block, source="ergostat", at=now - 600 + 60 * i, data={
            "seconds": 3.0, "exit": 0, "resources": {"cpu": cpu, "memory_peak": mem},
            **({"ai": {"cost_usd": usd, "cost": "reported", "tokens": {"total": 10}}} if usd else {})})
    got = costs(p, p.model.spec, None, now - 3600, now, 12, now=now)
    assert got["lines"] == ["", "modelling"]
    assert got["usd"]["day"] == {"": 0.05, "modelling": 0.1}
    assert got["usd"]["caps"]["modelling"]["by"] == "modelling.ai-daily"
    assert [r["who"] for r in got["usd"]["top"]] == ["improver", "gone"]
    rate = got["usd"]["per_hour"]["modelling"]
    assert len(rate) == 12 and abs(sum(rate) * (3600 / 12) / 3600 - 0.1) < 1e-9      # a rate: dollars per hour
    if got["cpu"]["measured"]:
        assert abs(sum(got["cpu"]["cores"]["modelling"]) * 300 - 3.0) < 1e-6
        assert max(got["memory"]["peak_mb"]["modelling"]) == 200.0
        assert all(v is not None for v in got["memory"]["peak_mb"][""])            # a level, stepped, never a gap
    else:
        assert got["cpu"]["why"] and got["cpu"]["cores"] == {}
    mine = costs(p, p.model.spec, "modelling", now - 3600, now, 12, now=now)        # its own Overview
    assert mine["lines"] == [""] and mine["usd"]["day"] == {"": 0.1}


def test_a_rate_read_now_and_then_is_a_line():
    assert held_between([None, 2.0, None, None, 5.0, None]) == [None, 2.0, 2.0, 2.0, 5.0, None]


def test_the_model_querys_costs_are_each_consumers_and_each_lines_series(tmp_path):
    """Round 6 (the costs kind deleted): `$system | costs` a row a consumer, its spend, CPU and memory over the window,
    its line; `| show cpu | as series` a series a line, as the costs panel drew them."""
    import pytest

    from ergostat.modelquery.answer import answer
    from ergostat.modelquery.parse import QueryError
    from ergostat.web.server import Live
    p = project(tmp_path / "chirp")
    now = time.time()
    for i, (block, usd, cpu, mem) in enumerate((("improver", 0.10, 2.0, 200e6), ("gone", 0.05, 0.5, 10e6))):
        p.events.add("agent.ran", item=block, source="ergostat", at=now - 600 + 60 * i, data={
            "seconds": 3.0, "exit": 0, "resources": {"cpu": cpu, "memory_peak": mem},
            "ai": {"cost_usd": usd, "cost": "reported", "tokens": {"total": 10}}})

    def ask(text):
        return answer(Live(p), p, text, {"system": ""}, now - 3600, now, 12, time.monotonic() + 10, False)
    got = ask("$system | costs | as table")
    names = [c["name"] for c in got["columns"]]
    rows = [dict(zip(names, r)) for r in got["rows"]]
    assert names == ["name", "kind", "line", "spend", "cpu", "memory", "link"]
    assert [(r["name"], r["line"], r["spend"]) for r in rows] == [("improver", "modelling", 0.1), ("gone", None, 0.05)]
    assert rows[0]["link"] == "/agents/improver" and rows[0]["kind"] == "block"
    spend = ask("$system | costs | show spend | as series")
    assert [s["name"] for s in spend["series"]] == ["its own", "modelling"] and spend["unit"] == "$/h"
    assert abs(sum(spend["series"][1]["values"]) * (3600 / 12) / 3600 - 0.1) < 1e-9
    cpu = ask("$system | costs | show cpu | as series")
    assert cpu["unit"] == "cores" and (cpu["series"] or cpu.get("empty"))
    with pytest.raises(QueryError, match="one of spend, cpu or memory"):
        ask("$system | costs | show spend, cpu | as series")
