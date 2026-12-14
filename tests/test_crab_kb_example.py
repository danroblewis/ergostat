"""examples/crab-kb: the research knowledge base compiles, and a replay of its committed corpus (batch one, then
corpus-next/ twenty simulated minutes later) gives the expected flags and ACH ranking, with no network and no AI
(the programs are standard-library Python; the AI block is in ai.yaml, not included)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "crab-kb"
T0 = 1_796_300_000.0                       # 2026-12-03, about when the corpus was read
LATER = 20 * 60


def ergostat(root: Path, *args: str, timeout: float = 300) -> subprocess.CompletedProcess:
    env = {**os.environ, "KB_NOW": str(T0)}           # the half-lives' today: the same flags on any later day
    return subprocess.run([sys.executable, "-m", "ergostat", "-C", str(root), *args],
                          capture_output=True, text=True, timeout=timeout, env=env)


def recording(path: Path) -> None:
    lines = []
    for folder, start in (("corpus", T0), ("corpus-next", T0 + LATER)):
        n = 0
        for f in sorted((EXAMPLE / folder).glob("*.jsonl")):
            for line in f.read_text().splitlines():
                if line.strip():
                    ev = json.loads(line)
                    lines.append({"at": start + n * 0.05, "event": ev["event"], "source": "corpus",
                                  "item": ev["item"], "data": ev.get("data", {})})
                    n += 1
    path.write_text("".join(json.dumps(x) + "\n" for x in lines))


def items(root: Path, materialization: str) -> dict[str, dict]:
    p = ergostat(root, "item", "--materialization", materialization, "--json", "-n", "5000")
    assert p.returncode == 0, p.stderr
    return {i["id"]: i for i in json.loads(p.stdout)["items"] if i["materialization"] == materialization}


def test_the_example_checks_clean(tmp_path):
    p = ergostat(EXAMPLE, "check")
    assert p.returncode == 0, p.stdout + p.stderr
    assert p.stdout.startswith("ok"), p.stdout
    assert "12 of 12 goals closed by a loop" in p.stdout


@pytest.mark.slow
def test_a_replay_of_the_corpus_flags_what_it_should_and_ranks_the_hypotheses(tmp_path):
    root = tmp_path / "kb"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns(".state", "__pycache__"))
    rec = tmp_path / "corpus.jsonl"
    recording(rec)
    p = ergostat(root, "run", "--replay", str(rec), "--serial", "--after", "15m", timeout=900)
    assert p.returncode == 0, p.stdout[-3000:] + p.stderr[-3000:]

    # the leader before the second batch (the ach program's rankings recorded by then), and after it
    p = ergostat(root, "event", "--type", "kb.hypothesis.ranked", "--json", "-n", "5000", "--since", "3650d")
    assert p.returncode == 0, p.stderr
    state_then: dict[str, str] = {}
    for e in sorted(json.loads(p.stdout), key=lambda e: e["seq"]):
        if e["time"] < T0 + LATER:
            state_then[e["item"]] = e["data"]["state"]
    after = items(root, "hypothesis")
    for q, (first, then) in EXPECT_LEADERS.items():
        mine = [h for h, i in after.items() if q in (i["fields"].get("question") or [])]
        assert [h for h in mine if state_then.get(h) == "leading"] == [first], (q, state_then)
        assert [h for h in mine if after[h]["state"] == "leading"] == [then], (q, {h: after[h]["state"] for h in mine})

    assertions = items(root, "assertion")
    flagged = {a for a, i in assertions.items() if i["state"] in ("secondary-only", "broken", "stale")}
    assert EXPECT_FLAGGED <= flagged, sorted(flagged)
    assert all(i["state"] != "made" for i in assertions.values())            # every assertion checked
    assert assertions[EXPECT_BROKEN]["state"] == "broken"

    notes = items(root, "note")
    assert notes[EXPECT_DUPLICATE]["state"] in ("duplicate", "merged")
    assert all(i["state"] not in ("draft", "leased") for i in notes.values())    # every note linked

    questions = items(root, "question")
    for q in EXPECT_ANSWERED:
        assert questions[q]["state"] in ("answered", "accepted"), (q, questions[q]["state"], questions[q]["fields"])
    for q in EXPECT_RESEARCHING:
        assert questions[q]["state"] == "researching", (q, questions[q]["state"], questions[q]["fields"])

    assert questions["question/check-traps"]["fields"]["threshold"] > 3             # the owner's rejections raised it
    assert "note/hoop-nets-and-snares" in questions["question/check-traps"]["fields"]["rejected"]

    research = items(root, "research")
    kinds = {i["fields"].get("kind") for i in research.values()}
    assert {"question", "primary", "reverify", "cell", "sensitivity"} <= kinds, kinds
    done = {r for r, i in research.items() if i["state"] == "done"}
    assert {"research/question-best-bait", "research/sensitivity-what-holds-traps-back--2015-advisory",
            "research/reverify-action-level"} <= done, sorted(done)
    assert any(i["fields"].get("kind") == "cell" and i["state"] == "done" for i in research.values()), \
        {r: (i["state"], i["fields"].get("why")) for r, i in research.items() if i["fields"].get("kind") == "cell"}

    evidence = items(root, "evidence")
    assert evidence["evidence/what-drives-catch--bay-catch-2013"]["fields"]["diagnosticity"] == 0    # fits every one


# What the committed corpus must give (README.md, "What a replay shows").
EXPECT_LEADERS = {                       # question: (leader after batch one, leader after batch two)
    "question/what-holds-traps-back": ("hypothesis/what-holds-traps-back--h1-domoic-acid",
                                       "hypothesis/what-holds-traps-back--h2-whales"),
    "question/what-drives-catch": ("hypothesis/what-drives-catch--h1-ocean", "hypothesis/what-drives-catch--h1-ocean"),
}
EXPECT_FLAGGED = {
    "assertion/2016-reopen", "assertion/2018-rec-open", "assertion/price-strike", "assertion/bait-squid",   # secondary only
    "assertion/first-light", "assertion/2021-advocacy",
    "assertion/bait-chicken",                                                                          # a misquote
    "assertion/trap-validation", "assertion/meat-fill-commercial", "assertion/da-symptoms",            # past half-life
    "assertion/2026-da-north",
}
EXPECT_BROKEN = "assertion/bait-chicken"
EXPECT_DUPLICATE = "note/keeping-dungeness-again"
EXPECT_ANSWERED = ["question/size-limit", "question/inside-the-bay", "question/check-traps", "question/best-bait",
                   "question/how-old-legal", "question/what-holds-traps-back", "question/what-drives-catch"]
EXPECT_RESEARCHING = ["question/pier-time", "question/destruct-dissolve"]
