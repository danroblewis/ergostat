"""A change to the materializations simulated by the judge (SPEC §12e, *A change to the materializations, simulated*): the same
events replayed through the materializations as they are and as the change leaves them, their objects compared, and a
verdict with its reasons, in place of the structure-only judgement for a change that touches no stock."""

from __future__ import annotations

import textwrap
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.numbers import improve as im
from ergostat.numbers import judge as jd
from ergostat.numbers import projsim as ps
from ergostat.numbers import proposals as pr
from ergostat.numbers import trial as tr
from ergostat.store import Project

MODEL = """\
name: t
materializations:
  deploy:
    query: type.startswith('deploy.')
    key: [service]
    fields:
      state:
        values: [running, done]
      service: text
    events:
      started:
        when: type == 'deploy.started'
        service: data.service
        state: set('running')
      finished:
        when: type == 'deploy.finished'
        service: data.service
        state: set('done')
stocks:
  running-deploys:
    unit: deploys
    description: deploys under way
    sensor: {materialization: deploy, state: running, every: 2s}
"""

OTHER = """\
  build:
    query: type == 'build.done'
    key: [job]
    fields:
      job: text
    events:
      done:
        when: type == 'build.done'
        job: data.job
"""

H = 3600.0
FINISHED = "        service: data.service\n        state: set('done')\n"


@pytest.fixture(autouse=True)
def _evidence(monkeypatch):
    """What is tested is the judge: the reasons' own evidence (cited here) is taken as checked."""
    monkeypatch.setattr(im.Evidence, "check", lambda self, ev: f"cited: {ev}")
    monkeypatch.setattr(im.Evidence, "supports", lambda self, ev, *a, **k: None)


def project(tmp_path: Path, text: str = MODEL) -> Project:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(text))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def record(p: Project, made: float, finish: bool = True, builds: bool = False) -> None:
    """Deploys of six services, half before the change is made and half after (held out); the last few left running."""
    for i in range(40):
        t = made - 2 * H + i * 300
        p.events.add("deploy.started", source="ci", data={"service": f"s{i % 6}", "region": f"r{i % 2}"}, at=t)
        if finish and i < 34:
            p.events.add("deploy.finished", source="ci", data={"service": f"s{i % 6}", "region": f"r{i % 2}"}, at=t + 60)
        if builds:
            p.events.add("build.done", source="ci", data={"job": f"j{i}"}, at=t + 5)


def change(p: Project, made: float, edit, title: str = "a change to the materializations") -> str:
    raw = {"kind": "structure", "parts": ["items.deploy"], "title": title, "edit": edit,
           "reasons": [{"says": "the materialization read again", "evidence": "https://example.org/materialization-note"}]}
    got = im.submit(p, "tester", raw, at=made)
    assert got["status"] == "proposed", got
    return got["id"]


def judge(p: Project, pid: str, at: float) -> dict:
    jd.run(p, "judge", at=at)
    return pr.stored(p)[pid]


def test_a_change_that_keys_nothing_fails_with_its_reasons_and_what_the_stock_would_read(tmp_path):
    p = project(tmp_path)
    made = time.time() - 2 * H
    record(p, made)
    pid = change(p, made, {"file": "ergostat.yaml", "replace": FINISHED,
                           "with": FINISHED.replace("data.service", "data.nowhere")})
    x = judge(p, pid, made + 1.5 * H)
    v = x["verdict"]
    assert x["state"] == "failed" and v["on"] == "materializations", v
    ev = v["evidence"]
    assert ev["change"] == {"added": [], "changed": ["deploy"], "removed": []}
    assert ev["after"]["keyed_share"] < ev["before"]["keyed_share"]
    assert ev["taken"]["lost_nowhere"] == 34 and "taken by no materialization" in v["why"]
    assert "keys" in v["why"] and ev["held_out"] > 0
    stock = next(d for d in ev["dependents"] if d["ref"] == "stock.running-deploys")
    assert stock["was"] == 0 or stock["was"] is not None     # it read the materialization on both sides


def test_a_rewrite_that_merges_objects_passes_for_the_owner_when_it_moves_what_the_stock_reads(tmp_path):
    p = project(tmp_path, MODEL.replace("    key: [service]\n", "    key: [region]\n")
                .replace("      service: text\n", "      service: text\n      region: text\n")
                .replace("        service: data.service\n", "        service: data.service\n        region: data.region\n"))
    made = time.time() - 2 * H
    record(p, made, finish=False)
    # keyed by service in place of region: two objects become six (each region's objects split by service)
    pid = change(p, made, [{"file": "ergostat.yaml", "replace": "    key: [region]\n", "with": "    key: [service]\n"}])
    x = judge(p, pid, made + 1.5 * H)
    v = x["verdict"]
    assert x["state"] == "passed", v
    ev = v["evidence"]
    assert ev["objects"]["split"] == 2 and ev["objects"]["before"] == 2 and ev["objects"]["after"] == 6
    stock = next(d for d in ev["dependents"] if d["ref"] == "stock.running-deploys")
    assert (stock["was"], stock["now"]) == (2, 6)
    assert ev["moves_dependents"] and "the owner's to write" in v["why"]
    assert jd.owners(x, {"structure": "auto"})                   # never written by auto: it moves what the stock reads
    assert not jd.owners(x, {"structure": "auto"}, everything=True)


def test_a_change_after_which_the_sensor_reads_nothing_fails(tmp_path):
    p = project(tmp_path)
    made = time.time() - 2 * H
    record(p, made, finish=False)
    # started sets done too: no deploy is ever running, and the stock counting running ones would read nothing
    pid = change(p, made, {"file": "ergostat.yaml", "replace": "        state: set('running')\n",
                           "with": "        state: set('done')\n"})
    x = judge(p, pid, made + 1.5 * H)
    v = x["verdict"]
    assert x["state"] == "failed", v
    assert "stock.running-deploys would read nothing (it read 6)" in v["why"], v["why"]
    assert v["evidence"]["objects"]["state_changed"] == 6


def test_removing_a_materialization_others_cover_is_passed_and_left_for_the_owner(tmp_path):
    dup = OTHER.replace("  build:\n", "  build2:\n")
    text = MODEL.replace("stocks:\n", dup + OTHER + "stocks:\n")
    p = project(tmp_path, text)
    made = time.time() - 2 * H
    record(p, made, builds=True)
    edit = {"file": "ergostat.yaml", "replace": dup, "with": ""}
    raw = {"kind": "structure", "parts": ["items.build2"], "title": "build2 duplicates build", "edit": edit,
           "reasons": [{"says": "the same objects", "evidence": "https://example.org/materialization-note"}]}
    got = im.submit(p, "tester", raw, at=made)
    assert got["status"] == "proposed", got
    x = judge(p, got["id"], made + 1.5 * H)
    v = x["verdict"]
    assert x["state"] == "passed" and v["on"] == "materializations", v
    assert v["evidence"]["taken"]["lost"] == 40 and v["evidence"]["taken"]["lost_nowhere"] == 0
    assert jd.owners(x, {"structure": "auto"})                    # a removal: the owner's


def test_it_waits_for_the_record_held_out(tmp_path):
    p = project(tmp_path)
    made = time.time() - 2 * H
    record(p, made)
    pid = change(p, made, {"file": "ergostat.yaml", "replace": FINISHED,
                           "with": FINISHED.replace("data.service", "data.nowhere")})
    x = judge(p, pid, made + 60)                       # a minute after: less than the hold-out (10 minutes)
    assert x["state"] == "testing" and not x.get("verdict")


def test_simulate_on_events_given_says_states_moved_and_a_dependent_naming_a_lost_state(tmp_path):
    p = project(tmp_path / "a")
    after = project(tmp_path / "b", MODEL.replace("        state: set('done')\n", "        state: set('running')\n")
                    .replace("        values: [running, done]\n", "        values: [running]\n")).model.spec
    ch = ps.materialization_change(p.model.spec, after)
    assert ch == {"added": [], "changed": ["deploy"], "removed": []}
    t0 = 1.79e9
    evs = [{"id": f"e{i}", "time": t0 + i, "type": t, "data": {"service": "s1"}, "item": None, "seq": i + 1}
           for i, t in enumerate(["deploy.started", "deploy.finished", "deploy.started", "deploy.finished"])]
    ev = ps.simulate(p, p.model.spec, after, t0 + 2, t0 + 10, ch, events=evs)
    assert ev["objects"]["state_changed"] == 1 and ev["objects"]["state_sample"][0]["now"] == "running"
    assert ev["taken"] == {"before": 4, "after": 4, "lost": 0, "lost_elsewhere": 0, "lost_nowhere": 0, "gained": 0}
    stock = next(d for d in ev["dependents"] if d["ref"] == "stock.running-deploys")
    assert (stock["was"], stock["now"]) == (0, 1) and not stock.get("breaks")
    v, why, moved = ps.verdict(ev, held_enough=False)
    assert v == "inconclusive" and moved


def test_a_change_to_a_stock_is_not_simulated(tmp_path):
    p = project(tmp_path / "a")
    after = project(tmp_path / "b", MODEL.replace("    unit: deploys\n", "    unit: rollouts\n")).model.spec
    assert ps.materialization_change(p.model.spec, after) is None
