"""The laws of the model algebra (docs/proposals/model-algebra.md 8.1) as property tests on generated models (8.2),
and the guard on the widening steps (6.1, L8).

Each law runs on ``ALGEBRA_MODELS`` models, seeds from ``ALGEBRA_SEED`` (0). The default is the fast run, 12 models:
the fewest from seed 0 on which every failure ``known.LAWS_TODAY`` lists shows (the last to show, L2's ``loops``, first
does on the eleventh), so the check that a known failure is gone still means it; a violation only a larger sample
draws is the fuller runs' to find. They are asked for: ``ALGEBRA_MODELS=50`` (the implementer's loop, and section 8.2's unit-suite run), 200 the doc's full run, by hand
(README.md, *Fast and full*). A failure prints the seed, each violating pair of queries and the model's YAML is
rebuilt by ``python -m tests.model_algebra.show SEED``.

Against today's engine (``ALGEBRA_ENGINE=current``) a law's violations must be exactly ``known.LAWS_TODAY``:
the doc's phase 0 criterion, "the failures are exactly 5.4's list". A law that today's language cannot even say
(groups, sub-queries, forks) is xfail(strict) there. Against any other engine, a law holds with no violation and no
query unsupported."""

from __future__ import annotations

import os
from collections import defaultdict

import pytest

from . import known, laws
from .adapter import is_current

FAST = 12                     # the fast run (the default): every known failure shows from seed 0 (see above)
MODELS = int(os.environ.get("ALGEBRA_MODELS", str(FAST)))
SEED = int(os.environ.get("ALGEBRA_SEED", "0"))


def _findings(generated, law: str):
    out = []
    for k in range(MODELS):
        w = generated(SEED + k)
        out += [(w.facts.seed, f) for f in laws.check_world(w, SEED + k, {law})]
    return out


def _by_family(found):
    fams: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for seed, f in found:
        fams[f.family][f.status].append((seed, f.detail))
    return fams


def _explained(fam: str, knowns: set[str]) -> bool:
    return any(part in knowns for part in fam.split(" · "))


def _say(fams, which) -> str:
    lines = []
    for fam in sorted(which):
        for seed, d in fams[fam]["violated"][:3]:
            lines.append(f"  [{fam}] seed {seed}: {d}")
    return "\n".join(lines)


def _check(generated, law):
    fams = _by_family(_findings(generated, law))
    assert fams, f"{law}: nothing was checked"
    violated = {f for f, s in fams.items() if s["violated"]}
    unsupported = {f for f, s in fams.items() if s["unsupported"] and not s["ok"] and not s["violated"]}
    if is_current():
        want = known.LAWS_TODAY.get(law, set())
        unexplained = {f for f in violated if not _explained(f, want)}
        missing = {k for k in want if not any(k in f.split(" · ") for f in violated)}
        assert not unexplained, f"{law} is violated in families not in known.LAWS_TODAY:\n{_say(fams, unexplained)}"
        assert not missing, (f"{law} now holds for {sorted(missing)}: take them out of known.LAWS_TODAY "
                             "(an engine moving toward the algebra)")
        new = {f for f in fams if set(f.split(" · ")) & known.NEW_FAMILIES}
        assert unsupported == new, ("today's engine answers a family in new words, or cannot answer one in old "
                                    f"words: {sorted(unsupported ^ new)}")
    else:
        allowed = known.ALGEBRA_LAWS.get(law, set())
        violated = {f for f in violated if not _explained(f, allowed)}
        assert not violated, f"{law} is violated:\n{_say(fams, violated)}"
        assert not unsupported, f"{law}: the engine has no form for {sorted(unsupported)}"


@pytest.mark.slow
@pytest.mark.parametrize("law", ["L1", "L2", "L3", "L4"])
def test_a_law_on_generated_models(generated, law):
    """L1 never grows, L2 idempotent, L3 commute (the FIXED steps), L4 views select nothing."""
    _check(generated, law)


GROUP_LAWS = ["L5", "L6", "L7", "L9", "L10"]


@pytest.mark.slow
@pytest.mark.parametrize("law", [pytest.param(x, marks=pytest.mark.xfail(
    is_current(), reason="groups, sub-queries and forks are new (9.1 to 9.8)", strict=True)) for x in GROUP_LAWS])
def test_a_set_law_on_generated_models(generated, law):
    """L5 union, L6 intersection and difference, L7 a step distributes over a group, L9 into a group, L10 a fork."""
    fams = _by_family(_findings(generated, law))
    violated = {f for f, s in fams.items() if s["violated"]}
    unsupported = {f for f, s in fams.items() if s["unsupported"]}
    assert not unsupported, f"{law}: the engine has no form for {sorted(unsupported)}"
    assert not violated, f"{law} is violated:\n{_say(fams, violated)}"


def test_conversions_read_only_the_slices_cover(story1):
    """5.2's promise for a converting step: it reads only the data the slice covers. ``costs`` ignores the slice today
    (5.4 item 4); ``runs`` reads the slice's blocks."""
    found = laws.cover_findings(story1)
    violated = {f.family for f in found if f.status == "violated"}
    if is_current():
        assert violated == known.COVER_TODAY, [f.detail for f in found if f.status == "violated"]
    else:
        assert not violated, [f.detail for f in found if f.status == "violated"]


# ---- L8: only listed steps widen (6.1): the lists live in parse.py beside the grammar (20.2), never restated here
PARSE = os.environ.get("ALGEBRA_PARSE", "ergostat.modelquery.parse")


@pytest.mark.xfail(is_current(), reason="parse.py has no WIDENING, FIXED or WALKING yet (20.2)", strict=True)
def test_the_widening_guard():
    """WIDENING is ``with`` and the groups (at the start, and after a pipe with a widening member), and nothing else.
    A new widening step needs this list and this test changed together, and a reviewer sees both (6.1). The two watched
    rules, a box's cover and the process view's materialization, are kept with their reasons and are never precedent."""
    import importlib
    parse = importlib.import_module(PARSE)
    widening = {str(x) for x in parse.WIDENING}
    assert "with" in widening
    assert all(x == "with" or "group" in x for x in widening), (
        f"a step that grows what it is given: {sorted(widening)}; see docs/proposals/model-algebra.md 6.2")
    walking = {str(x) for x in parse.WALKING}
    assert walking == {"around", "connecting", "path", "first", "has", "lacks"}, walking   # (has, lacks: 21.4)
    fixed = {str(x) for x in parse.FIXED}
    assert {"goal", "materialization", "block", "keep", "where", "drop", "about", "in", "system", "loop", "item",
            "budget"} <= fixed | {"loops through"}, fixed
    assert not fixed & walking and not fixed & widening
