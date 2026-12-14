"""modelling_adaboost and modelling_random_forest: modelling2's inference with each class's key voted on by an ensemble
of weak rules (numbers/ensemble.py), taught by ergostat's own object-ness evidence. Their settings load; neither sits
beside modelling or modelling2; the ensembles learn, stop by their goal, budget, stuck or plateau, follow new data and
are deterministic given a seed; and a stream of events becomes a written materialization through their steps."""

from __future__ import annotations

import random
import textwrap
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.library.run import ensembles as ens
from ergostat.library.run import modelling_adaboost as ma
from ergostat.library.run import modelling_random_forest as mr
from ergostat.numbers import ensemble as en
from ergostat.spec import read
from ergostat.store import Project

from tests.test_modelling2 import orders

NAMES = ("modelling_adaboost", "modelling_random_forest")


def project(tmp_path: Path, name: str, with_: str = "{accept: all}") -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(f"""\
        name: t
        uses:
          modelling:
            use: {name}
            with: {with_}
        """))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


@pytest.mark.parametrize("name", NAMES)
def test_it_loads_with_its_settings_and_brings_its_loop_and_no_ai(tmp_path, name):
    knobs = ("{accept: all, seed: 7, margin: 0.2, teach: 3, rounds: 10, target: 0.1, rate: 0.5}"
             if name == "modelling_adaboost" else
             "{accept: owner, seed: 7, margin: 0.2, teach: 3, trees: 20, min-trees: 4, target: 0.2, plateau: 0.02, "
             "depth: 2}")
    p = project(tmp_path, name, knobs)
    spec, problems = read(p.model.path, extremes=False)
    assert not [x for x in problems if x.level == "error"]
    assert {"ergostat.field", "ergostat.key", "ergostat.candidate", "ergostat.unexplained"} <= set(spec.items)
    assert not [b for b in spec.blocks.values() if b.type == "ai"]
    fit = "booster" if name == "modelling_adaboost" else "grower"
    for n in ("profiler", "key-finder", "candidate-finder", "validator", "candidate-writer", "drift-checker", "teacher",
              fit):
        assert spec.blocks[n].type == "program" and f"{name} " in str(spec.blocks[n].params.get("run")), n
    assert "--seed 7" in str(spec.blocks["key-finder"].params.get("run"))
    assert {"examples-labelled", "ensemble-fit"} <= set(spec.goals)


@pytest.mark.parametrize("other", ["modelling", "modelling2", "modelling_random_forest"])
def test_it_is_never_beside_another_modelling(tmp_path, other):
    (tmp_path / "ergostat.yaml").write_text(f"name: t\nuses:\n  a: {{use: modelling_adaboost}}\n  b: {{use: {other}}}\n")
    _, problems = read(tmp_path / "ergostat.yaml", extremes=False)
    assert [x.code for x in problems if x.level == "error"] == ["two-modellings"]


# ---- the ensembles


def separable(n=60, seed=1, noise=0.0):
    rng = random.Random(seed)
    ex = {}
    for i in range(n):
        x = [rng.random() for _ in range(len(en.FEATURES))]
        y = 1 if x[2] > 0.5 else -1
        if rng.random() < noise:
            y = -y
        ex[f"e{i:03d}"] = {"x": x, "y": y, "cls": "c", "fam": "f", "path": f"p{i}"}
    return ex


def test_adaboost_fits_to_its_goal_and_its_log_weights_are_a_fold_over_its_stumps():
    ex = separable()
    b = en.Boost()
    got = b.run(ex, rounds=40, target=0.05, most=10)
    assert got["state"] == "fit" and got["error"] <= 0.05 and 1 <= got["stumps"] <= 10
    s = b.s["stumps"][0]
    assert s["f"] == 2 and s["alpha"] > 0
    x, y = ex["e000"]["x"], ex["e000"]["y"]
    assert en.log_weight(b.s["stumps"], x, y) == sum(t["alpha"] for t in b.s["stumps"] if en.stump_vote(t, x) != y)
    assert b.run(ex)["rounds"] == 0                         # at its goal: nothing more


def test_adaboost_is_spent_by_its_budget_stuck_on_noise_and_new_labels_start_it_again():
    ex = separable(noise=0.35, seed=4)
    b = en.Boost()
    got = b.run(ex, rounds=3, target=0.0, most=10)
    assert got["state"] in ("spent", "stuck") and got["stumps"] <= 3
    assert b.run(ex, rounds=3, target=0.0)["rounds"] == 0  # given up: until the data changes
    ex["new"] = {"x": [0.9] * len(en.FEATURES), "y": 1}
    got = b.run(ex, rounds=3, target=0.0, most=1)
    assert b.s["since"] <= 1 and got["examples"] == len(ex)
    flat = {f"z{i}": {"x": [0.5] * len(en.FEATURES), "y": 1 if i % 2 else -1} for i in range(10)}
    assert en.Boost().run(flat, target=0.0)["state"] == "stuck"   # no stump better than chance


def test_the_forest_grows_to_its_plateau_measures_out_of_bag_and_is_deterministic():
    ex = separable(n=80)
    a, b = en.Forest(seed=3), en.Forest(seed=3)
    for _ in range(30):
        ga = a.run(ex, trees=40, least=6, target=0.1, most=2)
        b.run(ex, trees=40, least=6, target=0.1, most=2)
        if ga["state"] in ("rested", "full"):
            break
    assert ga["state"] == "rested" and 6 <= ga["trees"] < 40 and ga["error"] <= 0.1
    assert a.s == b.s                                       # the same seed, the same forest
    assert en.Forest(seed=4).run(ex, least=2, most=2)["trees"] == 2


def test_a_full_forest_retires_its_oldest_trees_grown_on_old_data():
    ex = separable(n=40)
    f = en.Forest(seed=1)
    for _ in range(5):
        f.run(ex, trees=4, least=4, target=0.0, plateau=0.0, most=2)
    assert len(f.s["trees"]) == 4 and f.s["state"] == "full"
    first = [t["id"] for t in f.s["trees"]]
    ex.update({f"n{k}": v for k, v in separable(n=40, seed=9).items()})       # the data doubled
    got = f.run(ex, trees=4, least=4, target=0.0, plateau=0.0, most=2)
    assert got["retired"] == 2 and len(f.s["trees"]) == 4
    assert [t["id"] for t in f.s["trees"]][:2] == first[2:]                  # the oldest went first


def test_the_vote_keeps_modelling2s_choice_unless_it_is_not_objects_and_another_is():
    assert en.decide({"a": 0.1, "b": 0.9}, "a", 0.3) == "a"
    assert en.decide({"a": -0.5, "b": 0.2}, "a", 0.3) == "a"
    assert en.decide({"a": -0.5, "b": 0.6, "c": 0.9}, "a", 0.3) == "c"
    assert en.decide({"a": -1.0, "b": 1.0}, "a", 0.3) == "b"


def test_the_teacher_is_spent_where_the_vote_is_unsure_and_the_key_follows_it(monkeypatch):
    from ergostat.numbers.projinfer import infer as inf
    asked = []
    monkeypatch.setattr(en, "teacher", lambda rows, times, idx, p: (asked.append(p), (1 if p == "b" else -1, 2.0))[1])
    monkeypatch.setattr(inf, "cls_of_row", ["src/t"] * 10)
    pool = [{"path": "a", "card": 9, "rows": 10, "multi": 8, "once": False},
            {"path": "b", "card": 5, "rows": 10, "multi": 5, "once": False}]
    ex, dec = {}, {}
    v = en.Voter(lambda x: 0.0, ex, dec, margin=0.3, budget=1)
    assert v(None, None, list(range(10)), pool, pool[0]) is pool[0]          # one label: not enough to change it
    assert len(asked) == 1 and v.taught == 1
    v = en.Voter(lambda x: 0.0, ex, dec, margin=0.3, budget=5)
    assert v(None, None, list(range(10)), pool, pool[0]) is pool[1]
    assert dec["src/t"]["chosen"] == "b" and dec["src/t"]["default"] == "a"
    sure = en.Voter(lambda x: 0.9, {}, {}, margin=0.3, budget=5)
    asked.clear()
    sure(None, None, list(range(10)), pool, pool[0])
    assert not asked                                                         # sure: the teacher not asked


# ---- the steps, end to end


@pytest.mark.parametrize("name,mod", [("modelling_adaboost", ma), ("modelling_random_forest", mr)])
def test_a_stream_becomes_a_written_materialization_through_its_steps(tmp_path, monkeypatch, capsys, name, mod):
    p = project(tmp_path, name)
    orders(p, 40)
    monkeypatch.chdir(tmp_path)
    assert mod.main(["unexplained"]) == 0 and mod.main(["fold"]) == 0 and mod.main(["profile"]) == 0
    assert mod.main(["keys", "--teach", "4", "--seed", "1"]) == 0
    keyed = [e["data"] for e in p.events.query(n=None, type="ergostat.key.keyed")]
    assert any(k["key"] == "data.order_id" for k in keyed), keyed
    text = (tmp_path / "ergostat.yaml").read_text()
    assert "  order:" in text and "# inferred:" in text
    capsys.readouterr()
    for cmd in (["unsure"], ["error"], ["size"]):
        assert mod.main(cmd) == 0
    out = capsys.readouterr().out.split()
    assert int(out[0]) >= 0 and 0.0 <= float(out[1]) <= 1.0 and int(out[2]) >= 0
    assert mod.main(["teach", "--most", "3"]) == 0 and mod.main(["fit"]) == 0
    from ergostat.numbers.projinfer import store as st
    with st.opened(p) as c:
        examples = st.meta(c, ens.EXAMPLES, {})
        model = st.meta(c, "ens." + name.split("_", 1)[1], {})
    assert examples and all(len(x["x"]) == len(en.FEATURES) for x in examples.values())
    assert model.get("state") in ("waiting", "fit", "boosting", "spent", "stuck", "growing", "rested", "full")
    assert mod.main(["nothing"]) == 2
