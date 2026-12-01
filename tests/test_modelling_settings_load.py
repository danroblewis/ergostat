"""The modelling template loads under every setting the owner may give it (the owner, 2026-12-01: "something from my
subsystem is trying to mark a block as having an outflow that doesn't exist as a flow"). Its parts come and go with
its settings (``if:``/``unless:``), and a part that names another must come and go with it: 156f8dc0b was one that did
not ("'changes-sent-back' is not a flow" with review off). Each setting's every value with the others as aws-sim has
them, and the settings that drop parts (ai, pages, review, redesign) in every combination."""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest

from ergostat.spec import read

ALL_ON = {"ai": "true", "pages": "auto", "accept": "all", "discover": "true", "record-use": "true", "ladder": "draft",
          "rules": "true", "review": "auto", "redesign": "auto", "rung": "ai"}
VALUES = {"ai": ["true", "false"], "pages": ["auto", "ask", "off"], "accept": ["all", "auto", "owner"],
          "discover": ["true", "false"], "record-use": ["true", "false"], "ladder": ["draft", "off"],
          "rules": ["true", "false"], "review": ["auto", "off"], "redesign": ["auto", "ask", "off"],
          "rung": ["ai", "person", "program"]}
DROPS = ("ai", "pages", "review", "redesign")


def settings() -> list[dict]:
    out = [dict(ALL_ON)]
    for k, vs in VALUES.items():
        out += [{**ALL_ON, k: v} for v in vs if v != ALL_ON[k]]
    out += [{**ALL_ON, **dict(zip(DROPS, combo, strict=True))} for combo in itertools.product(*(VALUES[k] for k in DROPS))]
    seen, unique = set(), []
    for s in out:
        key = tuple(sorted(s.items()))
        if key not in seen:
            seen.add(key)
            unique.append(s)
    return unique


def test_modelling_loads_under_every_setting(tmp_path):
    bad = {}
    for i, s in enumerate(settings()):
        if s["rung"] == "program":
            s = {**s, "run": "echo"}
        f = tmp_path / str(i) / "ergostat.yaml"
        f.parent.mkdir()
        f.write_text("name: m\nuses:\n  modelling:\n    use: modelling\n    with: {"
                     + ", ".join(f"{k}: {v}" for k, v in s.items()) + "}\n")
        _, problems = read(Path(f), extremes=False)
        errors = [str(x) for x in problems if x.level == "error"]
        if errors:
            bad[str(s)] = errors[:3]
    assert not bad, bad


ASKED_ONLY = ("page-drafter", "page-adapter", "query-drafter")    # run when the owner asks on the page, never by the engine


def test_a_block_asked_only_on_the_page_serves_no_goal(tmp_path):
    """The owner (2026-12-01): "the page drafter keeps exiting with 1 ... it also wasted a significant portion of my AI
    budget". A goal on page-drafter (1a421b88b) had the engine start it on its own whenever questions-open was above 0,
    each run drafting with the AI and refused, then started again. A block the page asks serves no goal and has no
    schedule, whatever the settings."""
    f = tmp_path / "ergostat.yaml"
    f.write_text("name: m\nuses:\n  modelling:\n    use: modelling\n    with: {"
                 + ", ".join(f"{k}: {v}" for k, v in ALL_ON.items()) + "}\n")
    spec, problems = read(Path(f), extremes=False)
    assert not [x for x in problems if x.level == "error"]
    for name in ASKED_ONLY:
        b = spec.blocks.get(name)
        if b is None:
            continue
        assert not getattr(b, "goal", None), f"{name} serves {b.goal}: the engine would start it on its own"
        assert not getattr(b, "every", None) and not getattr(b, "schedule", None), f"{name} has a schedule"
