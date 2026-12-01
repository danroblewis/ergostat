"""A role walking down the whole ladder, simulated (scripts/ladder_sim.py; docs/bible/proposals/ladder-moves.md):
person → AI → narrow AI → program → rule → retired, each move proposed in the Inbox with its evidence and written
only on the owner's answer; approval sampled; a drift of the true policy returning the role a phase; the retired
check passed once the work disappears; and nothing changed outside the role's valve. A fake clock, no AI, no sleep."""

import importlib.util
from pathlib import Path

from ergostat.ladder import moves

SIM = Path(__file__).resolve().parents[1] / "scripts" / "ladder_sim.py"


def sim():
    spec = importlib.util.spec_from_file_location("ladder_sim", SIM)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_a_role_walks_down_the_whole_ladder_and_is_retired(tmp_path, monkeypatch):
    monkeypatch.setattr(moves, "SAMPLES", (1.0, 0.5))        # a shorter approval: every one, then 1 in 2, then alone
    said = []
    got = sim().walk(tmp_path / "m", ticks=4000, seed=7, say=said.append)
    path = got["path"]
    order = ["person + ai assist", "person + ai approval", "ai alone", "ai + narrow-ai shadow",
             "ai + narrow-ai approval", "narrow-ai alone", "narrow-ai + program shadow", "program alone",
             "program + rule shadow", "rule alone", "rule + retired check", "retired"]
    at = [next((i for i, s in enumerate(path) if s.startswith(o)), None) for o in order]
    assert None not in at, path
    assert at == sorted(at), path                            # in order, down the ladder
    assert got["retired"], path
    # the drift: agreement dropped under approval and the role went back to shadow, said plainly
    assert got["drifted"] and got["returned"], said
    back = path.index("ai + narrow-ai approval")
    assert "ai + narrow-ai shadow" in path[back + 1:], path
    assert any(s.startswith("    returned: matched") for s in said), said
    # every move was an answer: one ladder.moved or .returned for each change of phase the owner accepted
    ev = got["events"]
    assert ev.get("ladder.moved", 0) >= 10 and ev.get("ladder.returned", 0) >= 1, ev
    assert ev.get("ergostat.model.changed", 0) == ev["ladder.moved"] + ev["ladder.returned"], ev
    # sampling: decisions left out by the draw are counted, and approvals held were answered by the incumbent
    assert ev.get("ladder.skipped", 0) > 0 and got["sampled_out"] > 0
    assert ev.get("ladder.approved", 0) > 0 and ev.get("ladder.corrected", 0) > 0 and got["held_answered"] > 0
    assert ev.get("ladder.decided", 0) >= ev.get("ladder.compared", 0) > 0
    # nothing outside the role's valve was changed
    assert got["outside"] == []
