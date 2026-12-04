"""An external block's rung (SPEC §9.5; docs/proposals/block-type-names.md §1): with no agent of a declared kind it has
none, "not known", and the run records, the model query, the Blocks view, the agent's page and the leases say so alike;
with an agent of a kind, that kind, everywhere."""

from __future__ import annotations

import textwrap

from ergostat import model as mdl
from ergostat.store import Project

MODEL = """\
name: ext
stocks:
  backlog: {unit: items}
flows:
  arrivals: {to: backlog}
blocks:
  outside:
    type: external
    in: stock.backlog
    out: flow.arrivals
"""


def project(tmp_path, text: str = MODEL) -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(text))
    m = mdl.load(tmp_path)
    assert m.spec is not None, [str(e) for e in m.errors]
    return Project(m)


def rungs(p: Project) -> dict:
    from ergostat.blockdiagram import diagram
    from ergostat.claims.record import rung_of
    from ergostat.leases.terms import terms
    from ergostat.modelquery.graph import graph_of
    from ergostat.numbers.improve import _rung
    spec = p.model.spec
    d = diagram(p.model, {})              # (it reads what it moves: in a loop, drawn)
    node = next(n for n in d["nodes"] if n.get("id") == "blk:outside")
    return {"claims": rung_of(spec, "outside"), "improve": _rung(spec, "outside"),
            "model": p.model.agents["outside"].kind, "query": graph_of(p.model).nodes["block.outside"].props["rung"],
            "diagram": node.get("tier"), "lease": terms(spec, spec.blocks["outside"])["tier"]}


def test_an_external_block_with_no_agent_has_no_known_rung_everywhere(tmp_path):
    from ergostat.web.agent_spec import _rung_why
    p = project(tmp_path)
    assert set(rungs(p).values()) == {None}, rungs(p)
    assert "not known" in _rung_why(p.model.spec, p.model.spec.blocks["outside"])
    assert p.model.agents["outside"].rung is None


def test_an_external_block_on_an_agent_of_a_kind_has_that_rung_everywhere(tmp_path):
    p = project(tmp_path, MODEL.replace("    type: external\n", "    type: external\n    agent: them\n") +
                "agents:\n  them: {kind: person, external: true}\n")
    assert set(rungs(p).values()) == {"person"}, rungs(p)
