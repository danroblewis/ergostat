"""A program drafted by the AI tier for a decision-like role (ergostat/ladder/draft/program.py, boxed.py, offer.py;
docs/proposals/role-decomposition.md phase 2; the owner, 2026-12-01: "yes, with a configuration for human approval,
default to human approval, `accept: all` removes human approval"). No test spends AI: tests/fake_ai.py answers as
scripted. The program is replayed sandboxed on every kept run, sent back with the runs it got wrong, offered with its
replay and sandbox, held for the owner, and once approved shadows the role sandboxed."""

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.inbox import answer, entries, policy
from ergostat.ladder import readings as rd
from ergostat.ladder.draft import boxed, offer, rule
from ergostat.ladder.draft import run as dr
from ergostat.spec.engine import Engine
from ergostat.store import Project

PY = sys.executable
FAKE = Path(__file__).parent / "fake_ai.py"
pytestmark = pytest.mark.skipif(boxed.available() is not None, reason="a drafted program runs only sandboxed")


def _no_namespaces() -> bool:
    from ergostat import sandbox
    return sandbox.backend() == "bwrap" and subprocess.run(["bwrap", "--unshare-all", "--ro-bind", "/", "/", "true"],
                                                           capture_output=True).returncode != 0


# a program replayed or shadowing runs in the sandbox: as the other Linux-sandbox tests, skipped where bwrap is there
# but cannot make its namespaces (Docker's syscall filter)
boxed_runs = pytest.mark.skipif(_no_namespaces(), reason="bwrap cannot make its namespaces here (in the dev container: "
                                                         "scripts/in_container.sh --sandbox)")

ROLE = """
import json, sys
ctx = json.loads(sys.stdin.read().strip().splitlines()[-1])
d = ctx["event"]["data"]
print(json.dumps({"decision": "big" if d["seats"] * d["price"] > 600 else "small"}))
"""
RIGHT = """```python
import json, sys
d = json.loads(sys.stdin.read())["event"]["data"]
print(json.dumps({"decision": "big" if d["seats"] * d["price"] > 600 else "small"}))
```"""
WRONG = "```python\nimport json\nprint(json.dumps({'decision': 'small'}))\n```"


def project(tmp_path, monkeypatch, answers, accept="owner", programs="ask", role=ROLE) -> tuple[Project, Path]:
    f = tmp_path / "answers.json"
    f.write_text(json.dumps(answers))
    monkeypatch.setenv("ERGOSTAT_AI", str(FAKE))
    monkeypatch.setenv("ERGOSTAT_FAKE_AI", str(f))
    (tmp_path / "role.py").write_text(role)
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(f"""
        name: t
        uses:
          modelling: {{use: modelling, with: {{ladder: draft, ai: true, accept: {accept}, drafted-programs: {programs}}}}}
        blocks:
          sizer:
            type: ai
            description: says whether an order is big
            prompt: Say whether the order is big.
            run: {PY} role.py
            every: 1h
        """))
    return Project(mdl.load(tmp_path)), f


def runs(p, n: int, start: int = 0) -> None:
    e = Engine(p, say=lambda s: None)
    for i in range(start, start + n):
        ev = p.events.add("order.placed", item=f"order/{i}", source="shop",
                          data={"seats": (i * 7) % 40 + 1, "price": (i * 13) % 60 + 1})
        e.run_block(p.model.spec.blocks["sizer"], "event", extra={"event": ev})


def prompts(f: Path) -> list[str]:
    q = Path(str(f) + ".prompts")
    return [json.loads(x) for x in q.read_text().splitlines()] if q.exists() else []


def drafted(p, monkeypatch, **kw):
    return dr.run(p, ai=True, daily=10.0, **kw)


@boxed_runs
def test_no_rule_reproduces_it_so_a_program_is_drafted_replayed_and_sent_back_with_its_misses(tmp_path, monkeypatch):
    p, f = project(tmp_path, monkeypatch, [WRONG, RIGHT])
    runs(p, 30)
    from ergostat.ladder import inputs
    r = rule.distill(inputs.kept(p, "sizer"))
    assert r["reproduced"][0] / r["reproduced"][1] < rule.SHARE      # (no lookup or threshold makes it)
    got = drafted(p, monkeypatch)
    assert got["drafted"] == [{"role": "sizer", "rung": "program", "candidate": "sizer-program",
                               "said": "agreed on 30 of the 30 kept runs"}]
    asked = prompts(f)
    assert len(asked) == 2 and "Say whether the order is big." in asked[0] and '"seats"' in asked[0]
    assert "Your last program got these runs wrong" in asked[1] and "got these runs wrong" not in asked[0]
    assert (tmp_path / "drafted" / "sizer.py").read_text().startswith("import json, sys")
    (e,) = [x for x in entries.entries(p) if x["id"] == "ladder/sizer:draft"]
    assert "+++ b/drafted/sizer.py" in e["change"]["diff"] and "seats" in e["change"]["diff"]
    assert "sandboxed" in e["evidence"]["why"] and "agreed on 30 of the 30" in e["evidence"]["why"]
    assert e["waits"].startswith("a drafted program waits for you")


@boxed_runs
def test_approved_it_shadows_the_role_sandboxed_and_agrees(tmp_path, monkeypatch):
    p, _ = project(tmp_path, monkeypatch, [RIGHT])
    runs(p, dr.MIN_KEPT)
    drafted(p, monkeypatch)
    answer.answer(p, p.model.spec, "ladder/sizer:draft", "approve")
    p = Project(mdl.load(tmp_path))
    c = p.model.spec.blocks["sizer-program"]
    assert c.drafted == "role-drafter" and c.type == "program" and "ergostat.ladder.draft.boxed" in c.params["run"]
    runs(p, 4, start=200)
    r = rd.readings(p, p.model.spec, "sizer")
    assert r["candidate_rung"] == "program" and r["agreement"]["said"] == "matched 4 of the 4 sampled"


def test_a_program_that_never_agrees_is_tried_and_not_offered(tmp_path, monkeypatch):
    p, f = project(tmp_path, monkeypatch, [WRONG])
    runs(p, dr.MIN_KEPT)
    got = drafted(p, monkeypatch)
    assert got["drafted"] == [] and len(prompts(f)) == 3                # TRIES calls at most
    assert offer.pending(p, p.model.spec, "sizer") is None
    assert "below 90%" in rd.fold(p, "sizer")["tried"]["why"]
    assert drafted(p, monkeypatch)["drafted"] == [] and len(prompts(f)) == 3   # not again within the day


def test_free_work_is_not_drafted_as_a_program(tmp_path, monkeypatch):
    free = ROLE.replace('print(json.dumps({"decision": "big" if d["seats"] * d["price"] > 600 else "small"}))',
                        'print(json.dumps({"event": "order.noted", "item": ctx["event"]["item"], '
                        '"data": {"note": "seats %d at %d" % (d["seats"], d["price"])}}))')
    p, f = project(tmp_path, monkeypatch, [RIGHT], role=free)
    runs(p, dr.MIN_KEPT)
    got = drafted(p, monkeypatch)
    assert got["drafted"] == [] and "free work, not a decision" in got["tried"][0]["why"] and not prompts(f)


def test_with_ai_off_only_a_rule_is_tried(tmp_path, monkeypatch):
    p, f = project(tmp_path, monkeypatch, [RIGHT])
    runs(p, dr.MIN_KEPT)
    got = dr.run(p, ai=False)
    assert got["drafted"] == [] and got["tried"][0]["why"] == "ai is off" and not prompts(f)


@boxed_runs
def test_accept_all_approves_a_drafted_program_unless_the_owner_keeps_it(tmp_path, monkeypatch):
    p, _ = project(tmp_path, monkeypatch, [RIGHT], accept="all", programs="owner")
    runs(p, dr.MIN_KEPT)
    drafted(p, monkeypatch, programs="owner")
    assert policy.run(p)["answered"] == []
    (e,) = [x for x in entries.entries(p) if x["id"] == "ladder/sizer:draft"]
    assert policy.owners(p, p.model.spec, e).startswith("drafted-programs: owner")
    other = tmp_path / "all"
    other.mkdir()
    p, _ = project(other, monkeypatch, [RIGHT], accept="all")
    runs(p, dr.MIN_KEPT)
    drafted(p, monkeypatch)
    assert [x["id"] for x in policy.run(p)["answered"]] == ["ladder/sizer:draft"]
    assert Project(mdl.load(other)).model.spec.blocks["sizer"].moving.to == "sizer-program"
