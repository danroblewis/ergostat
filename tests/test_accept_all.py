"""``accept: all`` (owner, 2026-11-29): every change the judge (and the reviewer) passes is written by policy, the
removals and rewires that ``auto`` leaves to the owner too, and each says it was ``accept: all``."""

import textwrap

from ergostat.numbers import judge as jd
from ergostat.spec import read


def _spec(tmp_path, accept: str):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(f"""\
        blocks:
          judge:
            type: judge
            accept: {accept}
        """), encoding="utf-8")
    spec, problems = read(tmp_path / "ergostat.yaml")
    return spec, [str(e) for e in problems if e.level == "error"]


def test_all_writes_every_kind_and_nothing_is_the_owners_alone(tmp_path):
    spec, errors = _spec(tmp_path, "all")
    assert not errors, errors
    pol = spec.improve
    assert pol.everything and set(pol.accept.values()) == {"auto"}
    removal = {"kind": "structure", "removes": True, "rewires": True, "verdict": {"on": "structure"}}
    assert jd.owners(removal, pol.accept) and not jd.owners(removal, pol.accept, pol.everything)
    assert jd.policy("judge", "structure", True) == "by policy (accept: all), written by judge"


def test_auto_still_leaves_removals_to_the_owner(tmp_path):
    spec, errors = _spec(tmp_path, "auto")
    assert not errors, errors
    assert not spec.improve.everything
    assert jd.owners({"kind": "structure", "removes": True}, spec.improve.accept, spec.improve.everything)
