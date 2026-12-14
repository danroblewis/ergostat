"""A rare kind of event of a written materialization's objects (projinfer/heal.py, *A rare kind*): one object in fifty ends
with it, so it never moves the healer's score past the slack nor comes five to a window, yet its key's values are the
materialization's objects under way, beyond chance: added as a kind of event with its own state (a finished one when no
object acts after it). A rare kind whose key-like field only collides with the objects' keys by chance is never
added. And the render farm (examples/modelling3-farm) offline: its job materialization takes job.failed, and no failed job
stays rendering."""

from __future__ import annotations

import math
import random
import textwrap
from pathlib import Path

from ergostat import model as mdl
from ergostat.numbers.projinfer import heal as hl
from ergostat.spec import trying
from ergostat.spec import workbench as wb
from ergostat.store import Project

RUN = """\
description: runs
query: (source == 'ci' and type == 'run.queued') or (source == 'ci' and type == 'run.started') or (source == 'ci' and type == 'run.done')
key: run
fields:
  run: null
  state:
    values: [queued, started, done]
events:
  queued: {when: source == 'ci' and type == 'run.queued', run: data.run, state: set('queued')}
  started: {when: source == 'ci' and type == 'run.started', run: data.run, state: set('started')}
  done: {when: source == 'ci' and type == 'run.done', run: data.run, state: set('done')}
"""


JOB = textwrap.dedent("""\
        description: jobs
        query: (source == 'farm-feed' and type == 'job.submitted') or (source == 'farm-feed' and type == 'job.started') or (source == 'farm-feed' and type == 'job.rendered')
        key: job
        fields:
          job: null
          state:
            values: [submitted, started, rendered]
        events:
          submitted: {when: source == 'farm-feed' and type == 'job.submitted', job: data.job, state: set('submitted')}
          started: {when: source == 'farm-feed' and type == 'job.started', job: data.job, state: set('started')}
          rendered: {when: source == 'farm-feed' and type == 'job.rendered', job: data.job, state: set('rendered')}
        """)


def _project(tmp_path: Path) -> Project:
    (tmp_path / "ergostat.yaml").write_text("name: t\n")
    return Project(mdl.load(tmp_path))


def _comp(p: Project, name: str = "run"):
    def comp(text: str):
        after, _, errors = trying.compiled(p, name, text)
        return None if errors or after is None else after.items.get(name)
    return comp


def runs(n: int, seed: int = 1, rare: float = 0.02, noise: str | None = None) -> list[dict]:
    """CI runs, one a minute: queued, started a little later, then done (most) or crashed (``rare`` of them, the run
    never heard of again). ``noise``: a rare kind of event (as rare as the crashes) whose ``ref`` names runs by chance:
    ``any`` (a run drawn from every run so far, mostly long done), ``tokens`` (a token, now and then a run's), one
    run in fifty."""
    rng = random.Random(seed)
    out, t = [], 1.7e9
    seen = []
    for i in range(n):
        r = f"run-{i:05d}"
        seen.append(r)
        at = t + 60 * i
        out.append({"type": "run.queued", "time": at, "data": {"run": r, "who": f"dev{rng.randint(1, 5)}"}})
        out.append({"type": "run.started", "time": at + 5 + rng.random() * 20, "data": {"run": r}})
        end = at + 30 + rng.expovariate(1 / 200)
        out.append({"type": "run.crashed" if rng.random() < rare else "run.done", "time": end, "data": {"run": r}})
        if noise and rng.random() < 0.02:
            ref = (rng.choice(seen) if noise == "any" else
                   rng.choice(seen) if rng.random() < 0.2 else f"tk-{rng.randrange(10**6):06d}")
            out.append({"type": "audit.note", "time": at + rng.random() * 60, "data": {"ref": ref, "ok": True}})
    out.sort(key=lambda e: e["time"])
    for k, e in enumerate(out):
        e.update(id=f"e{k:06d}", seq=k + 1, source="ci")
    return out


def _seen(comp, text: str, evs: list[dict], first: int = 200, window: int = 150) -> dict:
    """The healer's memory over the record: its reference on the first events, then window by window."""
    mem: dict = {}
    hl.begin(mem, text, comp(text), evs[:first])
    for a in range(first, len(evs), window):
        hl.scored(mem, text, comp, evs[a:a + window], a)
    return mem


def test_a_rare_finished_kind_of_its_objects_is_added_with_a_finished_state(tmp_path):
    p = _project(tmp_path)
    comp = _comp(p)
    evs = runs(1500)
    crashed = [e for e in evs if e["type"] == "run.crashed"]
    assert 15 <= len(crashed) <= 50                       # about one run in fifty
    mem = _seen(comp, RUN, evs)
    h = hl.health(hl.body_of(RUN), comp(RUN), evs[-150:], mem["ref"], set(mem["keys"]))
    assert h["score"] > 0.95                              # (no drift: the healer's CUSUM never fires on it)
    found = hl.kin_found(mem, hl.body_of(RUN))
    assert [f["family"] for f in found] == [["ci", "run.crashed"]], found
    assert found[0]["terminal"] and found[0]["path"] == "data.run" and found[0]["p"] < 1e-6
    r = hl.rare_kind(hl.body_of(RUN), mem)
    assert r and r["what"] == "new-kind" and r["kind"] == "additive" and r["evidence"], r
    body = hl.body_of(r["text"])
    assert body["events"]["crashed"]["state"] == "set('crashed')"
    assert body["fields"]["state"]["values"] == ["queued", "started", "done", "crashed"]   # finished: last
    k = comp(r["text"])
    assert k is not None
    items, *_ = wb.fold_all(k, evs)
    for e in crashed:
        assert items[e["data"]["run"]].state == "crashed"
    # proposed once; again only on a quarter more evidence
    tried = hl.kin_tried({}, r)
    assert hl.rare_kind(hl.body_of(RUN), mem, tried) is None
    # once it reads the family, it lacks nothing
    assert not hl.kin_found(mem, body)


def test_a_rare_kind_in_mid_life_is_placed_after_the_state_its_objects_were_in(tmp_path):
    p = _project(tmp_path)
    comp = _comp(p)
    evs = runs(1500)
    rng = random.Random(5)
    extra = []
    for e in evs:                                         # a run now and then retried before it starts
        if e["type"] == "run.queued" and rng.random() < 0.02:
            extra.append({"type": "run.retried", "time": e["time"] + 2, "data": {"run": e["data"]["run"]}})
    evs = sorted(evs + extra, key=lambda e: e["time"])
    for k, e in enumerate(evs):
        e.update(id=f"e{k:06d}", seq=k + 1, source="ci")
    mem = _seen(comp, RUN, evs)
    r = hl.rare_kind(hl.body_of(RUN), mem)
    assert r and r["families"] == [["ci", "run.retried"], ["ci", "run.crashed"]], r      # (the crashes too: one change)
    body = hl.body_of(r["text"])
    assert body["fields"]["state"]["values"] == ["queued", "retried", "started", "done", "crashed"]
    assert not next(f for f in r["evidence"] if f["family"][1] == "run.retried")["terminal"]


def test_a_rare_kind_colliding_with_its_keys_by_chance_is_not_added(tmp_path):
    p = _project(tmp_path)
    comp = _comp(p)
    for how in ("any", "tokens"):
        evs = runs(1500, seed=2, rare=0.0, noise=how)
        notes = [e for e in evs if e["type"] == "audit.note"]
        assert len(notes) >= 15
        mem = _seen(comp, RUN, evs)
        assert hl.kin_found(mem, hl.body_of(RUN)) == [], (how, mem["kin"]["fams"].get("ci\x1faudit.note"))
        assert hl.rare_kind(hl.body_of(RUN), mem) is None


def test_the_render_farm_offline_its_job_materialization_takes_failed_and_none_stays_rendering(tmp_path):
    """examples/modelling3-farm's stream (farm_stream.py's simulation, run offline): the job materialization as modelling2
    drafted it before any job failed (submitted, started, rendered); job.failed (one render in fifty) is added, and
    then every job still in started is rendering in the farm's own count."""
    p = _project(tmp_path)
    comp = _comp(p, "job")
    job = JOB
    evs, rendering = farm(4 * 3600)
    assert sum(e["type"] == "job.failed" for e in evs) >= 5
    first = sum(1 for e in evs if e["time"] < evs[0]["time"] + 3000)
    mem = _seen(comp, job, evs, first=first, window=300)
    r = hl.rare_kind(hl.body_of(job), mem)
    assert r and ["farm-feed", "job.failed"] in r["families"], r                   # (and job.cancelled, as rare)
    assert all(f["terminal"] for f in r["evidence"]), r["evidence"]
    failed = next(f for f in r["evidence"] if f["family"][1] == "job.failed")
    assert failed["on"] == "started" and failed["before"] == {"started": failed["named"]}, failed   # (all mid-render)
    assert hl.body_of(r["text"])["fields"]["state"]["values"][-2:] in (["cancelled", "failed"], ["failed", "cancelled"])
    k = comp(r["text"])
    items, *_ = wb.fold_all(k, evs)
    stuck = [i for i in items.values() if i.state == "started"]
    assert len(stuck) == rendering, (len(stuck), rendering)
    before, *_ = wb.fold_all(comp(job), evs)
    assert len([i for i in before.values() if i.state == "started"]) > rendering      # (the bug: failed kept rendering)


def test_the_farms_failed_jobs_are_found_after_a_handful_of_failures(tmp_path):
    """Each failed job was rendering when it failed, which few jobs are at any time: a handful of failures is evidence
    enough (the state its objects were in, against chance), however many jobs wait in the backlog."""
    p = _project(tmp_path)
    comp = _comp(p, "job")
    job = JOB
    for seed in (1, 3, 4, 5):
        evs, _ = farm(4 * 3600, seed)
        first = sum(1 for e in evs if e["time"] < evs[0]["time"] + 1200)
        mem: dict = {}
        hl.begin(mem, job, comp(job), evs[:first])
        at = None
        for a in range(first, len(evs), 100):
            hl.scored(mem, job, comp, evs[a:a + 100], a)
            if any(f["family"][1] == "job.failed" for f in hl.kin_found(mem, hl.body_of(job))):
                at = sum(1 for e in evs[:a + 100] if e["type"] == "job.failed")
                break
        assert at is not None and at <= 4, (seed, at)


def farm(secs: float, seed: int = 1) -> tuple[list[dict], int]:
    """examples/modelling3-farm/farm_stream.py's simulation, its clock run offline: its events, and the jobs rendering
    at the end."""
    rng = random.Random(seed)
    n, backlog, rendering, t, out = 0, [], {}, 0.0, []
    next_decision, next_price = 5.0, 0.0

    def say(ev, **data):
        out.append({"id": f"e{len(out):07d}", "seq": len(out) + 1, "source": "farm-feed", "type": ev,
                    "time": 1.7e9 + t, "data": data})
    while t < secs:
        rate = 4.0 / 60.0 * (1 + 0.6 * math.cos(2 * math.pi * t / 2400.0))
        if rng.random() < rate:
            n += 1
            j = f"job-{seed}-{n:06d}"
            backlog.append((j, t))
            say("job.submitted", job=j, user=f"artist{rng.randint(1, 9)}", frames=rng.randint(10, 400))
        for j, end in list(rendering.items()):
            if end <= t:
                del rendering[j]
                say("job.failed" if rng.random() < 0.02 else "job.rendered", job=j)
        for j, at in list(backlog):
            if t - at > 900 and rng.random() < 1 / 300:
                backlog.remove((j, at))
                say("job.cancelled", job=j)
        if t >= next_decision:
            admit = max(0, min(len(backlog), 20 - len(rendering)))
            say("dispatch.decision", limit=20, rendering=len(rendering), admitted=admit)
            for k in range(admit):
                j, _ = backlog.pop(0)
                rendering[j] = t + 1 + k * 0.05 + rng.expovariate(1 / 360.0)
                say("job.started", job=j, slot=f"s{len(rendering):02d}")
            next_decision += 60.0
        if t >= next_price:
            say("electricity.price", value=round(0.2 + 0.08 * math.sin(2 * math.pi * t / 3000) + rng.gauss(0, 0.01), 4))
            next_price += 120.0
        t += 1.0
    return out, len(rendering)


def test_a_rare_kind_whose_change_the_model_superseded_is_proposed_again(tmp_path, monkeypatch):
    """The model moved before the healer's change was written (another change written first): superseded, it drops out
    of the queue as if never made. The healer reads it so (not waiting on it for good) and proposes the kind again."""
    from ergostat.library.run import modelling2 as m2
    from ergostat.numbers import improve as im
    from ergostat.numbers import proposals as pr
    monkeypatch.setattr(im.Evidence, "check", lambda self, ev: f"cited: {ev}")      # (what is tested is the healer)
    monkeypatch.setattr(im.Evidence, "supports", lambda self, ev, *a, **k: None)
    (tmp_path / "ergostat.yaml").write_text("name: t\nuses:\n  modelling:\n    use: modelling2\n    with: {accept: all}\n"
                                            "materializations:\n  run:\n" + textwrap.indent(RUN, "    "))
    p = Project(mdl.load(tmp_path))
    raw = {"kind": "structure", "parts": ["items.run"], "title": "materialization run healed (new-kind)",
           "edit": {"file": "ergostat.yaml", "replace": "    description: runs\n", "with": "    description: ci runs\n"},
           "reasons": [{"says": "a kind of event of its objects", "evidence": "https://example.org/note"}]}
    got = im.submit(p, "drift-checker", raw)
    assert got["status"] == "proposed", got
    pr.event(p, got["id"], "superseded", {"why": "the model changed since it was made"})
    fam = ["ci", "run.crashed"]
    x = {"name": "run", "item": "run-1", "healing": {"change": got["id"], "what": "new-kind", "kind": "additive",
                                                      "why": "w", "families": [fam]},
         "kin_tried": {"ci\x1frun.crashed": 6, "ci\x1faudit.note": 3}}
    assert m2._follow(p, x, {}, pr.stored(p), {"healed": 0}) is True
    assert x["healing"]["change"] is None and x["healing"]["refused"] == "superseded"
    assert x["kin_tried"] == {"ci\x1faudit.note": 3}          # (its family free to be proposed again at once)
    assert m2._follow(p, x, {}, pr.stored(p), {"healed": 0}) is False


INSTANCE = textwrap.dedent("""\
        description: instances
        query: (source == 'ec2' and type == 'state.change')
        key: instance
        fields:
          instance: null
          state:
            values: [pending, running]
        events:
          change: {when: source == 'ec2' and type == 'state.change', instance: data.instance, state: data.state}
        """)


def test_a_state_its_objects_reach_later_that_it_does_not_have_is_a_drift_and_added(tmp_path):
    """aws-sim (2026-12-05): the instance materialization was written at 21 minutes, while its instances had only been
    pending and running; from 55 they were shut down and terminated, and the fold refused each such move (its state
    is not one of the materialization's), so the terminated stayed running and nothing drifted. A state value refused is
    now part of the materialization's score, and the healer adds the new states (the refusal read as the fold writes it)."""
    p = _project(tmp_path)
    comp = _comp(p, "instance")
    kind = comp(INSTANCE)
    assert kind is not None
    def evs(n: int, end: bool) -> list[dict]:
        out = []
        for i in range(n):
            for k, s in enumerate(["pending", "running"] + (["shutting-down", "terminated"] if end else [])):
                out.append({"id": f"{end}{i}-{k}", "time": 1.7e9 + 100 * i + 10 * k, "source": "ec2",
                            "type": "state.change", "data": {"instance": f"i-{end}{i}", "state": s}})
        return out
    before = hl.health(hl.body_of(INSTANCE), kind, evs(8, False), {}, set())
    assert before["parts"]["states"] == 0 and before["score"] == 1.0
    after = hl.health(hl.body_of(INSTANCE), kind, evs(8, True), {}, set())
    assert after["parts"]["states"] == 0.5 and after["score"] == 0.5, after["parts"]
    r = hl.new_states(hl.body_of(INSTANCE), kind, after)
    assert r is not None and "shutting-down" in r["why"] and "terminated" in r["why"], r
    fixed = comp(r["text"])
    assert hl.health(hl.body_of(r["text"]), fixed, evs(8, True), {}, set())["score"] == 1.0
