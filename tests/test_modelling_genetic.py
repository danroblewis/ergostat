"""modelling_genetic (docs/MODELLING_GENETIC.md): modelling2's inference, its candidates chosen as whole structures by a
genetic algorithm whose population's diversity a second loop holds. Its settings load; it never sits beside modelling2;
the algorithm is seeded (the same seed, the same generations); the controller steps the mutation size only outside its
band; a duplicate counts once; and a stream of events becomes a materialization written under accept: all."""

from __future__ import annotations

import random
import textwrap
import time
from pathlib import Path

from ergostat import model as mdl
from ergostat.library.run import modelling_genetic as mg
from ergostat.numbers.projinfer_genetic import ga
from ergostat.spec import read
from ergostat.store import Project

MODEL = """\
name: t
uses:
  modelling:
    use: modelling_genetic
    with: {WITH}
"""


def project(tmp_path: Path, with_: str = "{accept: all}") -> Project:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL.replace("{WITH}", with_)))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def errors(tmp_path: Path, text: str) -> list[str]:
    f = tmp_path / "ergostat.yaml"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)
    _, problems = read(f, extremes=False)
    return [str(x) for x in problems if x.level == "error"]


def test_it_loads_under_its_settings_and_brings_its_loops(tmp_path):
    for i, w in enumerate(["{accept: all}", "{accept: owner, population: 8, seed: 3, settle: 2, evals: 4}",
                           "{diversity: 0.4, deadband: 0.05, gain: 1, fitness: 0.9, every: 1m}"]):
        assert not errors(tmp_path / str(i), MODEL.replace("{WITH}", w)), w
    p = project(tmp_path / "x")
    spec = p.model.spec
    blocks = {n.split(".")[-1] for n in spec.blocks}
    assert {"breeder", "diversity-controller", "key-finder", "judge"} <= blocks, blocks
    assert not any(n.endswith("validator") for n in spec.blocks)
    assert any(n.endswith("mutation-size") for n in spec.stocks)
    assert any(n.endswith("diverse") for n in spec.goals)
    assert "ergostat.candidate" in spec.items
    assert not [b for b in spec.blocks.values() if b.type in ("ai", "agent")]


def test_it_is_never_beside_modelling2(tmp_path):
    got = errors(tmp_path, "name: t\nuses:\n  a: {use: modelling2}\n  b: {use: modelling_genetic}\n")
    assert any("two-modellings" in e or "not both" in e for e in got), got


SPACE = {"genes": ["a", "b", "c", "d"], "options": {g: [ga.OFF, "full", "nostate"] for g in "abcd"},
         "group": {"a": "1", "b": "1", "c": "2", "d": "3"}, "frozen": {}, "default": {g: "full" for g in "abcd"}}


def table(dup: bool = False) -> dict:
    t = {}
    for i, g in enumerate("abcd"):
        ev = list(range(i * 100, i * 100 + 50))
        t[ga.tkey(g, "full")] = {"net": 10.0 + i, "events": ev, "keys": ev[:10], "hard": True}
        t[ga.tkey(g, "nostate")] = {"net": 5.0, "events": ev, "keys": ev[:10], "hard": True}
    if dup:                                     # b takes a's events with a's keys: one materialization twice
        t[ga.tkey("b", "full")] = {**t[ga.tkey("a", "full")], "net": 30.0}
    return t


def run(seed: int, gens: int = 12, tab=None) -> list:
    tab = tab or table()
    pop = ga.founders(SPACE, 8, ga.rng_of(seed, -1))
    out = []
    for gen in range(gens):
        rk = ga.ranked(pop, SPACE, tab)
        out.append((round(rk[0][0], 3), ga.canon(rk[0][2], SPACE)))
        pop = ga.breed([m for _, _, m in rk], SPACE, 0.2, ga.rng_of(seed, gen), 8)
    return out


def test_the_search_is_seeded_and_finds_the_best_structure():
    assert run(1) == run(1)
    best = run(1, 25)[-1]
    assert best == (46.0, "full|full|full|full"), best        # every candidate at its best option
    assert [b for b, _ in run(2, 25)] == sorted(b for b, _ in run(2, 25))   # the elite: never worse


def test_a_duplicate_counts_once():
    tab = table(dup=True)
    s_both, _ = ga.score({"a": "full", "b": "full", "c": ga.OFF, "d": ga.OFF}, SPACE, tab)
    s_one, _ = ga.score({"a": ga.OFF, "b": "full", "c": ga.OFF, "d": ga.OFF}, SPACE, tab)
    assert s_one == 30.0 and s_both == 30.0 - ga.DUP
    assert run(4, 25, tab)[-1][1].startswith("off|full")


def test_the_diversity_controller_steps_only_outside_its_band_and_within_limits():
    assert ga.tune(0.1, 0.25, 0.25, 0.08, 2.0) == 0.1                 # in the band: nothing
    assert ga.tune(0.1, 0.30, 0.25, 0.08, 2.0) == 0.1
    up = ga.tune(0.1, 0.05, 0.25, 0.08, 2.0)
    assert up > 0.1 and abs(up - 0.1 * 2.718281828 ** 0.4) < 1e-6    # collapsed: raised
    assert ga.tune(0.1, 0.9, 0.25, 0.08, 2.0) < 0.1                   # wandering: lowered
    assert ga.tune(0.5, 0.0, 0.25, 0.0, 10.0) == ga.RATE_MAX
    assert ga.tune(0.05, 1.0, 0.25, 0.0, 10.0) == ga.RATE_MIN
    same = [{g: "full" for g in "abcd"}] * 4
    assert ga.diversity(same, SPACE) == 0.0
    assert ga.diversity([{g: "full" for g in "abcd"}, {g: ga.OFF for g in "abcd"}], SPACE) == 1.0


def test_a_changed_space_brings_immigrants_and_keeps_the_choices_still_there():
    pop = ga.founders(SPACE, 8, ga.rng_of(0, -1))
    wider = {**SPACE, "genes": [*SPACE["genes"], "e"], "options": {**SPACE["options"], "e": [ga.OFF, "full"]},
             "group": {**SPACE["group"], "e": "4"}, "default": {**SPACE["default"], "e": "full"}}
    new, n = ga.remap(pop, wider, ga.rng_of(0, 5), 8, table())
    assert n == 2 and len(new) == 8 and all(set(m) == set(wider["genes"]) for m in new)
    assert new[0]["e"] == "full"


def orders(p: Project, n: int = 40) -> None:
    t = time.time() - 3600
    rng = random.Random(3)
    for i in range(n):
        oid, cust = f"ord-{1000 + i}", f"cust-{i % 7}"
        steps = ["created", "paid", "shipped"] if i % 9 else ["created", "cancelled"]
        for k, s in enumerate(steps):
            p.events.add(f"order.{s}", source="shop", at=t + i * 30 + k * 7 + rng.random(),
                         data={"order_id": oid, "customer": cust, "status": s, "total": round(10 + i * 1.5, 2)})


def test_a_stream_becomes_a_written_materialization_under_accept_all(tmp_path, monkeypatch, capsys):
    p = project(tmp_path)
    orders(p, 40)
    monkeypatch.chdir(tmp_path)
    assert mg.main(["unexplained"]) == 0
    assert mg.main(["fold"]) == 0
    assert mg.main(["profile"]) == 0
    assert mg.main(["keys", "--seed", "1", "--settle", "2"]) == 0
    assert (tmp_path / "modelling_genetic" / "infer.db").exists() or (Path(p.dir) / "modelling_genetic" / "infer.db").exists()
    assert not (Path(p.dir) / "modelling2" / "infer.db").exists()          # its own state, never modelling2's
    v = [e for e in p.events.query(n=None, type="ergostat.candidate.validated") if e["data"].get("by") == "breeder"]
    assert v and v[0]["data"]["fitness"] >= 0.95 and v[0]["data"]["violations"] == 0
    text = (tmp_path / "ergostat.yaml").read_text()
    assert "  order:" in text and "# inferred:" in text
    capsys.readouterr()
    assert mg.main(["mutation"]) == 0 and 0 < float(capsys.readouterr().out) <= ga.RATE_MAX
    assert mg.main(["diversity", "--setpoint", "0.25"]) == 0 and 0 <= float(capsys.readouterr().out) <= 1
    assert mg.main(["champion"]) == 0 and float(capsys.readouterr().out) > 0
    assert mg.main(["tune"]) == 0 and mg.main(["evolve"]) == 0
    assert len(p.events.query(n=None, type="ergostat.candidate.written")) == 1
