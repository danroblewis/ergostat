"""An item's fields may have any name: a field called `name`, `kind` or `parent` (aws-sim's deployments have `name`)
is stored as the item's attribute, and building the graph does not fail on it."""

from __future__ import annotations

import os
import textwrap

from ergostat.slicequery import store

MODEL = """
materializations:
  deployment:
    query: key.startswith('deployment/')
    fields:
      name: text
      kind: text
      parent: text
    events:
      seen:
        when: type == 'deployment.seen'
        '...': data
"""


def test_a_field_named_like_a_graph_argument_is_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("ERGOSTAT_HOME", str(tmp_path / "home"))
    from ergostat import model as mdl
    from ergostat.store import Project
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL))
    m = mdl.load(tmp_path)
    assert m.spec is not None, [str(x) for x in getattr(m, "problems", [])]
    p = Project(m, note=False)
    p.events.add_many([{"type": "deployment.seen", "item": "deployment/web", "at": 1_700_000_000.0, "source": None,
                        "data": {"name": "web", "kind": "service", "parent": "shop"}, "causedby": None, "id": None}])
    g = store.build(p)
    i = next(i for i in range(len(g.kind)) if g.kind[i] == "item")
    assert {k: g.attrs[i].get(k) for k in ("name", "kind", "parent")} == {"name": "web", "kind": "service",
                                                                           "parent": "shop"}
    assert os.environ["ERGOSTAT_HOME"].endswith("home")
