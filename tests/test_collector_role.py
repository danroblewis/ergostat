"""A collector (SPEC §9.4; docs/proposals/block-type-names.md §6): a program block a daemon serves that outputs nothing
only records what happened outside. Its role is collector wherever roles and acting blocks are counted and drawn:
Spec.role, check's summary, explain, the Blocks view and the model query, never an actuator."""

from __future__ import annotations

import textwrap

from ergostat import model as mdl
from ergostat.spec import read

MODEL = """\
name: col
daemons:
  orders-feed:
    run: python3 feed.py
blocks:
  orders-feed: {type: program, daemon: orders-feed, description: "order events"}
  fixer:
    type: program
    run: ./fix.sh
    in: stock.backlog
    out: flow.done
stocks:
  backlog: {unit: items}
flows:
  done: {from: backlog}
"""


def test_a_daemons_program_block_that_outputs_nothing_is_a_collector_everywhere(tmp_path):
    from ergostat.blockdiagram import _Diagram
    from ergostat.spec.explain import Explainer
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL))
    spec, ps = read(tmp_path / "ergostat.yaml")
    assert not [p for p in ps if p.level == "error"], ps
    assert spec.role(spec.blocks["orders-feed"]) == "collector" and spec.blocks["orders-feed"].collector
    assert spec.role(spec.blocks["fixer"]) == "actuator" and not spec.blocks["fixer"].collector
    said = Explainer(spec).model()
    assert "1 block, 1 collector" in said, said
    m = mdl.load(tmp_path)
    assert _Diagram(m.spec, {}).block_fn("orders-feed")["role"] == "collector"
    from ergostat.modelquery.node import _who
    from ergostat.store import Project
    p = Project(m)

    class A:
        spec, model = m.spec, p.model
    assert _who(A, "orders-feed")["kind"] == "collector" and _who(A, "fixer")["kind"] == "block"


def test_checks_summary_counts_collectors_apart(tmp_path, capsys):
    from ergostat.cli import main
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL))
    main(["-C", str(tmp_path), "check"])
    out = capsys.readouterr().out
    assert "1 block · 1 collector · " in out, out
