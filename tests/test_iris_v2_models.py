"""The Iris models rewritten on the newer features (research/iris-v2/) check with no error, and use the features their
READMEs say they do: an outer loop as a goal type, emit blocks in place of programs, the 5% written once."""

from pathlib import Path

import pytest

from ergostat.spec import read

ROOT = Path(__file__).parent.parent / "research" / "iris-v2"
MODELS = ["one-plus-one", "genetic", "annealing"]


@pytest.mark.parametrize("name", MODELS)
def test_each_checks(name):
    spec, problems = read(ROOT / name / "ergostat.yaml")
    assert not [x for x in problems if x.level == "error"], problems
    emit = [b for b in spec.blocks.values() if getattr(b, "emitter", None) is not None]
    assert emit, "an emit block replaced a program"
    assert all(b.type == "emit" for b in emit), "written type: emit, not the old type: program"
    assert not [x for x in problems if x.code == "emit-block-type"], "no old form left"
    text = (ROOT / name / "ergostat.yaml").read_text()
    assert "until:" in text and "stall:" in text and "fresh: true" in text and "cycle: true" in text
    assert ".setpoint" in text and "0.05 *" not in text          # the 5% written once, in the goal


@pytest.mark.parametrize("name,setting", [("one-plus-one", "sigma"), ("genetic", "sigma"), ("annealing", "temperature")])
def test_the_outer_loop_is_a_goal_type(name, setting):
    spec, _ = read(ROOT / name / "ergostat.yaml")
    assert setting in spec.stocks and f"{setting}-steps" in spec.flows


def test_the_programs_it_replaced_are_gone():
    gone = {"one-plus-one": ["step_size.py", "mutate.py", "settle.py", "init_model.py"],
            "genetic": ["mutation_size.py", "rank.py"], "annealing": ["propose.py", "settle.py", "init_model.py"]}
    for name, files in gone.items():
        assert not [f for f in files if (ROOT / name / f).exists()], name
