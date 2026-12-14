"""The change pipeline of the modelling templates (SPEC §12e3): a change to the structure the judge passed goes into
shadow (the live events folded beside the materializations as they are, window by window, each simulated), through the
dry run to ready, is written by the judge within the churn budget, verified later, and reverted when it regressed:
by policy under accept: all when what it touched was inferred, else its undoing waits for the owner."""

from __future__ import annotations

import textwrap
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.library.uses import MODELLINGS
from ergostat.numbers import changepipe as cp
from ergostat.numbers import improve as im
from ergostat.numbers import judge as jd
from ergostat.numbers import proposals as pr
from ergostat.store import Project

MODEL = """\
name: t
uses:
  modelling:
    use: modelling2
    with: {WITH}
materializations:
  deploy:
{STAMP}    query: type.startswith('deploy.')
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
{EXTRA}"""

BUILD = """\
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
W = 600.0                 # one window: the judge's hold-out


@pytest.fixture(autouse=True)
def _evidence(monkeypatch):
    """What is tested is the pipeline: a change's own cited evidence is taken as checked."""
    real = im.Evidence.check

    def check(self, ev):
        return real(self, ev) if str(ev).startswith("regressed:") else f"cited: {ev}"
    monkeypatch.setattr(im.Evidence, "check", check)
    monkeypatch.setattr(im.Evidence, "supports", lambda self, ev, *a, **k: None)


def project(tmp_path: Path, with_: str = "{accept: all}", extra: str = "", stamp: bool = False) -> Project:
    text = MODEL.replace("{WITH}", with_).replace("{EXTRA}", extra).replace(
        "{STAMP}", "    # inferred: ergostat.model-change/abc123 (drafted by modelling2's programs)\n" if stamp else "")
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(text))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def again(p: Project) -> Project:
    return Project(mdl.load(Path(p.model.path).parent))


def deploys(p: Project, since: float, until: float, svc: bool = True, cancel: bool = False, builds: bool = False):
    """Deploys of six services every five minutes (some cancelled), each event carrying the service, and svc too."""
    t, i = since, 0
    while t < until:
        d = {"service": f"s{i % 6}", **({"svc": f"s{i % 6}"} if svc else {})}
        p.events.add("deploy.started", source="ci", data=d, at=t)
        p.events.add("deploy.cancelled" if cancel and i % 3 == 0 else "deploy.finished", source="ci", data=d, at=t + 60)
        if builds:
            p.events.add("build.done", source="ci", data={"job": f"j{i}"}, at=t + 5)
        t += 300
        i += 1


def submit(p: Project, made: float, edit, title: str, by: str = "drift-checker") -> str:
    raw = {"kind": "structure", "parts": [], "title": title, "edit": edit,
           "reasons": [{"says": "the materialization read again", "evidence": "https://example.org/materialization-note"}]}
    got = im.submit(p, by, raw, at=made)
    assert got["status"] == "proposed", got
    return got["id"]


REKEY = [{"file": "ergostat.yaml", "replace": "    key: [service]\n", "with": "    key: [svc]\n"},
         {"file": "ergostat.yaml", "replace": "      service: text\n", "with": "      service: text\n      svc: text\n"},
         {"file": "ergostat.yaml",
          "replace": "        when: type == 'deploy.started'\n        service: data.service\n",
          "with": "        when: type == 'deploy.started'\n        service: data.service\n        svc: data.svc\n"},
         {"file": "ergostat.yaml",
          "replace": "        when: type == 'deploy.finished'\n        service: data.service\n        state: set('done')\n",
          "with": "        when: type == 'deploy.finished'\n        service: data.service\n        svc: data.svc\n"
                  "        state: set('done')\n"
                  "      cancelled:\n        when: type == 'deploy.cancelled'\n        service: data.service\n"
                  "        svc: data.svc\n        state: set('done')\n"}]


def stage(p, pid):
    return cp.stage(p, pid)


def test_every_modelling2_template_carries_the_pipeline(tmp_path):
    for t in MODELLINGS[1:]:
        d = tmp_path / t
        d.mkdir()
        (d / "ergostat.yaml").write_text(f"name: t\nuses:\n  modelling:\n    use: {t}\n"
                                         f"    with: {{accept: all, churn: 7, shadow-windows: 2, verify-windows: 4}}\n")
        m = mdl.load(d)
        assert not [x for x in m.problems if x.level == "error"], (t, [str(x) for x in m.problems if x.level == "error"])
        s = m.spec
        for stock in ("changes-in-shadow", "changes-ready", "changes-written", "changes-reverted"):
            assert stock in s.stocks, (t, stock)
        assert "churn" in s.auxiliaries and "churn-bounded" in s.goals and "changes-through" in s.goals, t
        assert s.blocks["change-pipeline"].type == "program", t
        assert "ergostat.pipeline-change" in s.items, t
        assert not [x for x in m.problems if "churn" in str(x) or "change-pipeline" in str(x)], t
        cfg = cp.settings(s)
        assert (cfg["churn"], cfg["shadow-windows"], cfg["verify-windows"]) == (7, 2, 4), t


def test_a_delete_folds_in_shadow_window_by_window_then_is_dry_run_and_written(tmp_path):
    dup = BUILD.replace("  build:\n", "  build2:\n")
    p = project(tmp_path, "{accept: all, shadow-windows: 2}", BUILD + dup)
    made = time.time() - 5 * H
    deploys(p, made - 2 * H, made + 2 * H, builds=True)
    pid = submit(p, made, {"file": "ergostat.yaml", "replace": dup, "with": ""}, "build2 duplicates build")
    got = jd.run(p, "judge", at=made + 1000)           # passed (a removal others cover), into shadow: not written
    assert pr.stored(p)[pid]["state"] == "passed"
    st, led = stage(p, pid)
    assert st == "shadow" and led["class"] == "delete" and led["cost"] == 5 and led["windows"] == 2, led
    assert any(x["id"] == pid for x in got.get("piped") or [])
    assert "build2:" in (tmp_path / "ergostat.yaml").read_text()
    out = cp.run(p, at=made + 1000 + W + 30)           # one window of two: still in shadow
    assert stage(p, pid)[0] == "shadow" and out["shadow"] == 1
    assert len(stage(p, pid)[1]["done"]) == 1
    cp.run(p, at=made + 1000 + 2 * W + 30)             # both windows simulated, none failed; dry run: ready
    st, led = stage(p, pid)
    assert st == "ready" and [d["verdict"] for d in led["done"]] == ["passed", "passed"], led
    jd.run(p, "judge", at=made + 1000 + 2 * W + 60)    # the judge writes it, within the budget
    p = again(p)
    assert "build2" not in p.model.spec.items and "build" in p.model.spec.items
    assert stage(p, pid)[0] == "written"
    assert cp.churn(p, made + 1000 + 2 * W + 90) == 5


def test_over_the_churn_budget_a_ready_change_waits(tmp_path):
    dup = BUILD.replace("  build:\n", "  build2:\n")
    p = project(tmp_path, "{accept: all, shadow-windows: 0, churn: 4}", BUILD + dup)
    made = time.time() - 5 * H
    deploys(p, made - 2 * H, made + 2 * H, builds=True)
    pid = submit(p, made, {"file": "ergostat.yaml", "replace": dup, "with": ""}, "build2 duplicates build")
    jd.run(p, "judge", at=made + 1000)
    st, led = stage(p, pid)
    assert st == "ready" and "churn budget" in led["why"] and "costs 5" in led["why"], led
    assert "build2:" in (tmp_path / "ergostat.yaml").read_text()
    assert pr.stored(p)[pid]["state"] == "passed"


def test_a_change_failing_a_later_window_in_shadow_is_never_written(tmp_path):
    """Keyed by svc and taking the cancelled deploys: better on the first windows; then upstream stops sending svc,
    and the window simulated says it keys fewer of the events it reads: failed in shadow, its change failed."""
    p = project(tmp_path, "{accept: all, shadow-windows: 3}")
    made = time.time() - 6 * H
    deploys(p, made - 2 * H, made + 1000 + W, cancel=True)
    deploys(p, made + 1000 + W + 1, made + 1000 + 3 * W, svc=False, cancel=True)
    pid = submit(p, made, REKEY, "deploy keyed by svc, its cancelled deploys taken")
    jd.run(p, "judge", at=made + 1000)
    st, led = stage(p, pid)
    assert st == "shadow" and led["class"] == "rekey" and led["cost"] == 3, led
    cp.run(p, at=made + 1000 + 3 * W + 30)
    st, led = stage(p, pid)
    assert st == "failed" and "failed in shadow, window 2 of 3" in led["why"], led
    assert led["done"][0]["verdict"] in ("passed", "inconclusive")       # (a window of few events tells little)
    x = pr.stored(p)[pid]
    assert x["state"] == "failed" and x["verdict"]["on"] == "shadow"
    jd.run(p, "judge", at=made + 1000 + 3 * W + 60)
    assert "key: [service]" in (tmp_path / "ergostat.yaml").read_text()


def _regressed(tmp_path, stamp: bool):
    p = project(tmp_path, "{accept: all, shadow-windows: 0, verify-windows: 2}", stamp=stamp)
    made = time.time() - 6 * H
    deploys(p, made - 2 * H, made + 1000, cancel=True)
    pid = submit(p, made, REKEY, "deploy keyed by svc, its cancelled deploys taken")
    jd.run(p, "judge", at=made + 1000)                  # passed, no window in shadow: written at once
    p = again(p)
    assert "key: [svc]" in (tmp_path / "ergostat.yaml").read_text()
    st, led = stage(p, pid)
    assert st == "written" and led["at"] == made + 1000
    deploys(p, made + 1000, made + 1000 + 3 * W, svc=False, cancel=True)      # then svc is gone
    out = cp.run(p, at=made + 1000 + W)                 # too soon: not verified yet
    assert stage(p, pid)[0] == "written" and not out["regressed"]
    cp.run(p, at=made + 1000 + 2 * W + 30)
    return again(p), pid


def test_a_regressed_change_to_an_inferred_materialization_is_reverted_by_policy(tmp_path):
    p, pid = _regressed(tmp_path, stamp=True)
    st, led = stage(p, pid)
    assert st == "reverted", led
    assert pr.stored(p)[pid]["state"] == "regressed"
    text = (tmp_path / "ergostat.yaml").read_text()
    assert "key: [service]" in text and "key: [svc]" not in text
    undo = pr.stored(p)[led["revert"].rsplit("/", 1)[-1]]
    assert undo["state"] == "accepted" and undo["reverts"]["change"] == pid
    assert "accept: all" in undo["applied"]["policy"]
    assert cp.churn(p, made_at(led) + 1) == 6           # the change (rekey 3) and its undoing (3)


def made_at(led):
    return float(led["at"])


def test_a_regressed_change_to_a_declared_materialization_waits_for_the_owner(tmp_path):
    p, pid = _regressed(tmp_path, stamp=False)
    st, led = stage(p, pid)
    assert st == "held" and "waits for you in the Inbox" in led["why"] and "materialization deploy" in led["why"], led
    assert "key: [svc]" in (tmp_path / "ergostat.yaml").read_text()      # nothing undone by policy
    undo = pr.stored(p)[led["revert"].rsplit("/", 1)[-1]]
    assert undo["status"] == "pending" and undo["reverts"]["owner"]
    assert jd.owners(undo, {"structure": "auto"}, everything=True)       # never written by the judge's policy


def test_the_owners_own_changes_and_models_without_modelling2_are_not_piped(tmp_path):
    p = project(tmp_path)
    assert cp.applies(p.model.spec, {"kind": "structure", "made_by": "drift-checker"})
    assert not cp.applies(p.model.spec, {"kind": "structure", "made_by": "owner"})
    assert not cp.applies(p.model.spec, {"kind": "parameter", "made_by": "drift-checker"})
    assert not cp.applies(p.model.spec, {"kind": "structure", "made_by": "x", "reverts": {"change": "a"}})
    (tmp_path / "plain").mkdir()
    (tmp_path / "plain" / "ergostat.yaml").write_text("name: t\n")
    assert cp.settings(mdl.load(tmp_path / "plain").spec) is None


def test_a_kind_of_event_added_is_additive_and_a_kinds_key_changed_a_rekey(tmp_path):
    """A materialization taking one more kind of event (a healer's rare kind: job.failed) keeps its objects' ids: additive,
    no window in shadow; a kind it had keyed by another field is a re-key."""
    p = project(tmp_path)
    text = (tmp_path / "ergostat.yaml").read_text()

    def after(old: str, new: str):
        d = tmp_path / f"after{len(list(tmp_path.glob('after*')))}"
        d.mkdir()
        (d / "ergostat.yaml").write_text(text.replace(old, new))
        return mdl.load(d).spec
    added = after("        state: set('done')\n", "        state: set('done')\n      cancelled:\n"
                  "        when: type == 'deploy.cancelled'\n        service: data.service\n        state: set('done')\n")
    assert cp.classify(p.model.spec, added, {}) == "additive"
    rekeyed = after("        when: type == 'deploy.finished'\n        service: data.service\n",
                    "        when: type == 'deploy.finished'\n        service: data.svc\n")
    assert cp.classify(p.model.spec, rekeyed, {}) == "rekey"
