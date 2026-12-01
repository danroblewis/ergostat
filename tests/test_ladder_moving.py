"""``moving:`` on a block (docs/bible/proposals/ladder-moves.md §1): checked by ``check``. The candidate exists and is
on a lower rung (or the role retires); the phase fits the incumbent; a candidate shares the role's outputs and no
others."""

import textwrap

from types import SimpleNamespace

from ergostat import spec

HEAD = """
name: t
stocks:
  todo:
    sensor: {manual: true}
flows:
  done:
    from: todo
  done2:
    from: todo
"""


def load(tmp_path, blocks: str):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(HEAD) + "blocks:\n" + textwrap.indent(textwrap.dedent(blocks), "  "))
    compiled, problems = spec.read(tmp_path / "ergostat.yaml", extremes=False)
    return SimpleNamespace(spec=compiled), [x for x in problems if x.level == "error"]


ROLE = """
triage:
  type: person
  ask: sort it
  out: flow.done
  moving: {MOVING}
triage-ai:
  type: ai
  prompt: sort it
  out: flow.done
worker:
  type: program
  run: echo
  out: flow.done2
sorter:
  type: program
  run: echo
  out: block.worker
  moving: {to: sort-rule, phase: shadow, sample: 0.2, within: 10%}
sort-rule:
  type: compare
  in: stock.todo
  above: 3
  out: block.worker
"""


def test_a_person_assisted_by_an_ai_and_a_program_shadowed_by_a_rule_pass_check(tmp_path):
    """The two share flow.done with their candidates while they move: no 'two actuators'."""
    m, errors = load(tmp_path, ROLE.replace("{MOVING}", "{to: triage-ai, phase: assist}"))
    errs = [str(x) for x in errors]
    assert not [e for e in errs if "moving" in e or "already set" in e], errs
    mv = m.spec.blocks["triage"].moving
    assert (mv.to, mv.phase, mv.sample) == ("triage-ai", "assist", 1.0)
    s = m.spec.blocks["sorter"].moving
    assert (s.sample, s.within, s.share) == (0.2, 0.1, True)


def errors_of(tmp_path, moving: str) -> list[str]:
    _, errors = load(tmp_path, ROLE.replace("{MOVING}", moving))
    return [str(x) for x in errors if getattr(x, "code", "") in ("bad-moving", "unknown-ref")]


def test_a_candidate_on_a_higher_or_the_same_rung_is_refused(tmp_path):
    got = errors_of(tmp_path, "{to: sorter, phase: assist}")
    assert not [e for e in got if "rung below" in e]   # (a program is below a person: fine)
    assert any("is moving itself" in e for e in got) and any("acts only through the role's outputs" in e for e in got)
    _, errors = load(tmp_path, ROLE.replace("{MOVING}", "{to: triage-ai, phase: assist}")
                     .replace("moving: {to: sort-rule, phase: shadow, sample: 0.2, within: 10%}",
                              "moving: {to: triage-ai, phase: shadow}"))
    said = " ".join(str(x) for x in errors)
    assert "not on a rung below" in said and "sorter's (program)" in said


def test_the_phase_fits_the_incumbent(tmp_path):
    assert any("a person is assisted" in e for e in errors_of(tmp_path, "{to: triage-ai, phase: shadow}"))
    _, errors = load(tmp_path, ROLE.replace("{MOVING}", "{to: triage-ai, phase: approval}")
                     .replace("phase: shadow, sample: 0.2", "phase: assist, sample: 0.2"))
    assert any("assist is for a person" in str(x) for x in errors)


def test_a_missing_candidate_a_bad_sample_and_retired(tmp_path):
    assert any("'nobody' is not a block" in e for e in errors_of(tmp_path, "{to: nobody, phase: assist}"))
    assert any("sample" in e for e in errors_of(tmp_path, "{to: triage-ai, phase: approval, sample: 2}"))
    assert any("unknown" in e or "not a key" in e for e in errors_of(tmp_path, "{to: triage-ai, phase: assist, x: 1}"))
    assert not errors_of(tmp_path, "{to: retired}")
    assert any("phase check" in e for e in errors_of(tmp_path, "{to: retired, phase: shadow}"))
    assert any("only with to: retired" in e for e in errors_of(tmp_path, "{to: triage-ai, phase: check}"))


def test_a_candidate_commanding_more_than_the_role_is_refused(tmp_path):
    _, errors = load(tmp_path, """
        triage:
          type: person
          ask: sort it
          out: flow.done
          moving: {to: triage-ai, phase: assist}
        triage-ai:
          type: ai
          prompt: sort it
          out: [flow.done, flow.done2]
        """)
    assert any("acts only through the role's outputs" in str(x) for x in errors)


def test_without_a_move_two_blocks_on_one_flow_are_still_two_actuators(tmp_path):
    _, errors = load(tmp_path, ROLE.replace("  moving: {MOVING}\n", ""))
    assert any("already set by block" in str(x) for x in errors)
