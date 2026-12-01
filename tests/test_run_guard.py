"""The run guard (runguard.py, SPEC §9.1 *Failed runs in a row*): an AI block whose runs fail three times in a row is
held, an engine fault saying which block, how many runs, what they cost and the last error; nothing more starts or is
spent until it is resumed, its definition changes, or accept: all's cool-down passes; and every block's back-off after
failed runs grows (5 s, 10 s, 20 s ... 15 min)."""

import shlex
import sys
import textwrap

from ergostat import model as mdl
from ergostat import runguard as rg
from ergostat.cli import main as cli
from ergostat.spec import engine as eng
from ergostat.spec.engine import Engine
from ergostat.store import Project

# a stand-in claude that fails: a result message saying it cost $0.10, then exit 1; its calls counted in $FAKE_CALLS
FAKE = r'''#!{py}
import json, os, sys
sys.stdin.read()
with open(os.environ["FAKE_CALLS"], "a") as f:
    f.write("x")
print(json.dumps({"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "boom",
                  "total_cost_usd": 0.1, "num_turns": 1}))
sys.exit(1)
'''

PROJECT = """
name: guard
stocks:
  done:
    unit: things
flows:
  did:
    to: done
  tidied:
    to: done
blocks:
  dev:
    type: ai
    prompt: "Move what is waiting."
    model: haiku
    out: flow.did
  tidy:
    type: program
    run: exit 3
    out: flow.tidied
"""


def setup(tmp_path, monkeypatch, text: str = PROJECT):
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    fake = bindir / "claude"
    fake.write_text(FAKE.replace("{py}", sys.executable))
    fake.chmod(0o755)
    monkeypatch.setenv("FAKE_CALLS", str(tmp_path / "calls"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "home"))
    monkeypatch.setattr(eng, "AI_COMMAND", f"{shlex.quote(str(fake))} -p")
    (tmp_path / "proj").mkdir(exist_ok=True)
    (tmp_path / "proj" / "ergostat.yaml").write_text(textwrap.dedent(text))
    return Project(mdl.load(tmp_path / "proj"))


def calls(tmp_path) -> int:
    f = tmp_path / "calls"
    return len(f.read_text()) if f.exists() else 0


def resume(tmp_path, monkeypatch) -> int:
    monkeypatch.delenv("ERGOSTAT_SOCKET", raising=False)
    monkeypatch.delenv("ERGOSTAT_RUN", raising=False)
    monkeypatch.chdir(tmp_path / "proj")
    return cli(["block", "dev", "--resume"])


def failing(e, b, n: int) -> None:
    for _ in range(n):
        e.run_block(b, "command")


def test_an_ai_block_failing_three_times_is_held_and_spends_nothing_more_until_resumed(tmp_path, monkeypatch):
    p = setup(tmp_path, monkeypatch)
    said: list[str] = []
    e = Engine(p, say=said.append)
    b = p.model.spec.blocks["dev"]
    failing(e, b, 2)
    assert e.guard.held(b, e.spec) is None and e.guard.rows["dev"]["n"] == 2   # two: backing off, not held
    assert e.guard.backoff("dev") > 0 and not e.start(b, "command")
    failing(e, b, 1)
    f = e.faults.open[rg.part_of("dev")]
    assert f["runs"] == 3 and abs(f["cost_usd"] - 0.3) < 1e-9 and f["block"] == "dev"
    assert "dev: held after 3 failed runs in a row, which cost $0.30" in f["why"] and "exited 1" in f["why"]
    assert "ergostat block dev --resume" in f["why"]
    started = p.events.query(n=None, item="ergostat.fault/block/dev/guard", type="ergostat.fault.started")
    assert len(started) == 1, "recorded as an engine fault"
    n = calls(tmp_path)
    e.guard.rows["dev"]["at"] = 0.0                                  # its back-off long past: still held
    for _ in range(5):
        assert not e.start(b, "command")
    e.measured = True
    assert not e.dispatch.holds.open(b), "nor does it take an item"
    assert calls(tmp_path) == n, "nothing more spent"

    assert Engine(p, say=lambda s: None).guard.held(b, e.spec), "a restarted engine holds it still"

    assert resume(tmp_path, monkeypatch) == 0   # the owner resumes it
    ev = p.events.query(n=1, item="dev", type=rg.RESUMED)[0]
    assert ev["source"] == "person" and ev["data"]["by"] == "owner" and "held after 3" in ev["data"]["held"]
    e._ask(ev)                                                       # (as the engine follows it)
    assert e.guard.held(b, e.spec) is None and e.guard.backoff("dev") == 0
    assert rg.part_of("dev") not in e.faults.open
    assert p.events.query(n=1, item="ergostat.fault/block/dev/guard", type="ergostat.fault.cleared")
    failing(e, b, 1)                                                 # resumed: it runs again (three afresh)
    assert calls(tmp_path) == n + 1 and e.guard.held(b, e.spec) is None


def test_a_resume_while_no_engine_ran_is_read_from_the_record(tmp_path, monkeypatch):
    p = setup(tmp_path, monkeypatch)
    e = Engine(p, say=lambda s: None)
    b = p.model.spec.blocks["dev"]
    failing(e, b, 3)
    assert e.guard.held(b, e.spec)
    assert resume(tmp_path, monkeypatch) == 0
    again = Engine(p, say=lambda s: None)
    assert again.guard.held(b, again.spec) is None


def test_a_changed_definition_or_prompt_lifts_the_hold_and_a_reload_alone_does_not(tmp_path, monkeypatch):
    p = setup(tmp_path, monkeypatch)
    e = Engine(p, say=lambda s: None)
    b = p.model.spec.blocks["dev"]
    failing(e, b, 3)
    same = mdl.load(tmp_path / "proj").spec                          # reloaded, the block as it was
    assert e.guard.held(same.blocks["dev"], same)
    (tmp_path / "proj" / "ergostat.yaml").write_text(textwrap.dedent(PROJECT).replace("Move what is waiting.",
                                                                                      "Move what waits, carefully."))
    new = mdl.load(tmp_path / "proj").spec
    assert e.guard.held(new.blocks["dev"], new) is None
    assert rg.part_of("dev") not in e.faults.open


def test_under_accept_all_it_is_resumed_by_policy_after_the_cool_down_a_few_times_a_day(tmp_path, monkeypatch):
    from ergostat.inbox import policy
    monkeypatch.setattr(policy, "on", lambda spec: True)
    p = setup(tmp_path, monkeypatch)
    e = Engine(p, say=lambda s: None)
    b = p.model.spec.blocks["dev"]
    failing(e, b, 3)
    f = e.faults.open[rg.part_of("dev")]
    assert "accept: all resumes it at" in f["why"] and "15 min" in f["why"] and "resume 1 of at most 4" in f["why"]
    at = float(f["held_at"])
    assert e.guard.held(b, e.spec, now=at + rg.COOL - 1), "not before its cool-down"
    assert e.guard.held(b, e.spec, now=at + rg.COOL) is None
    r = p.events.query(n=1, item="dev", type=rg.RESUMED)[0]
    assert r["data"]["policy"] == rg.POLICY and r["data"]["resume"] == 1 and r["data"]["most"] == rg.RESUMES
    failing(e, b, 1)                                                 # its trial fails: held again at once
    f = e.faults.open[rg.part_of("dev")]
    assert f["runs"] == 4 and abs(f["cost_usd"] - 0.4) < 1e-9 and "30 min" in f["why"]
    for k in range(2, rg.RESUMES + 1):                               # 30, 60, 120 min ... then the owner's
        f = e.faults.open[rg.part_of("dev")]
        assert e.guard.held(b, e.spec, now=float(f["held_at"]) + rg.COOL * 2 ** (k - 1)) is None
        failing(e, b, 1)
    f = e.faults.open[rg.part_of("dev")]
    assert "it is left to you" in f["why"] and "retry_at" not in f
    assert e.guard.held(b, e.spec, now=float(f["held_at"]) + 8 * 3600), "no more by policy today"
    assert len([x for x in p.events.query(n=None, item="dev", type=rg.RESUMED) if x["data"].get("policy")]) == rg.RESUMES


def test_any_blocks_back_off_after_failed_runs_grows_to_minutes_and_a_program_is_never_held(tmp_path, monkeypatch):
    p = setup(tmp_path, monkeypatch)
    e = Engine(p, say=lambda s: None)
    b = p.model.spec.blocks["tidy"]
    assert [rg.wait(n) for n in range(1, 10)] == [5, 10, 20, 40, 80, 160, 320, 640, 900]
    for n in range(1, 6):
        e.run_block(b, "command")
        r = e.guard.rows["tidy"]
        assert r["n"] == n and abs(e.guard.backoff("tidy", now=r["at"]) - rg.wait(n)) < 1e-6
    assert not e.start(b, "command")
    assert rg.part_of("tidy") not in e.faults.open, "a program spending no AI is backed off, never held"
    p.model.spec.blocks["tidy"].params["run"] = "true"
    e.guard.rows["tidy"]["at"] = 0.0
    e.run_block(b, "command")                                        # one that ends well: the count starts afresh
    assert "tidy" not in e.guard.rows and e.guard.backoff("tidy") == 0


def test_a_run_whose_output_is_all_refused_is_an_error_and_a_usage_limit_is_neither():
    assert rg.error_of({"exit": 0, "refused": 2}, False).startswith("its output refused")
    assert rg.error_of({"exit": 0, "refused": 2, "events": 1}, False) is None
    assert rg.error_of({"exit": 1, "note": "exited 1"}, True) == "exited 1"
    assert rg.error_of({"exit": 0}, False) is None


def test_the_fault_names_the_run_page():
    from ergostat.faults import do_of
    assert do_of(rg.part_of("dev"), {})["to"] == "/agents/dev"

