"""Modelling groups projections into systems (SPEC §12e, *Projections grouped into systems*; the owner, 2026-12-01):
a projection defined at the top level beside others is a request; the rule tier groups them from what links them (a
relation, a key they share by value, the same collector), one change a system, the parts about them moved with them;
a weak grouping goes to the AI tier; the judge passes a grouping whose systems hold more than crosses them; a drafted
projection is placed in a system. The fixture is shaped like examples/aws-sim's projections. No AI is called: the AI
tier's answer is a stand-in (``ERGOSTAT_AI``)."""

from __future__ import annotations

import json
import os
import stat
import textwrap
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.numbers import improve as im
from ergostat.numbers import judge as jd
from ergostat.numbers import proposals as pr
from ergostat.numbers import requests as rq
from ergostat.numbers import rules as ru
from ergostat.numbers import systemdraft as sd
from ergostat.numbers import yamledit as ye
from ergostat.store import Project

# name: (collector, its key field, its other fields, its states)
SHAPES = {
    "pod": ("k8s-feed", "pod", ["deployment"], ["pending", "running", "succeeded"]),
    "replica-set": ("k8s-feed", "rs", ["deployment"], ["active", "scaled-down"]),
    "deployment": ("k8s-feed", "deployment", [], ["progressing", "available"]),
    "hpa": ("k8s-feed", "hpa", ["deployment"], ["steady", "scaling"]),
    "target-group": ("lb-feed", "tg", ["elb"], ["active", "idle"]),
    "lb-target": ("lb-feed", "target", ["elb", "tg"], ["initial", "healthy", "draining"]),
    "instance": ("ec2-feed", "instance_id", [], ["pending", "running", "terminated"]),
    "volume": ("ebs-feed", "volume_id", ["instance_id"], ["creating", "in-use", "deleted"]),
    "database": ("rds-feed", "db_id", [], ["available", "backing-up"]),
    "task": ("ecs-feed", "task_arn", [], ["provisioning", "running", "stopped"]),
    "ci-run": ("deploy-feed", "run_id", ["commit"], ["queued", "building", "success"]),
    "rollout": ("deploy-feed", "rollout_id", ["commit"], ["progressing", "complete"]),
    "alert": ("paging-feed", "alert_id", ["incident_id"], ["firing", "resolved"]),
    "incident": ("paging-feed", "incident_id", [], ["opened", "resolved"]),
    "ticket": ("helpdesk-feed", "ticket_id", ["requester_id"], ["new", "open", "solved"]),
    "user": ("helpdesk-feed", "user_id", ["organization_id"], ["active"]),
    "organization": ("helpdesk-feed", "organization_id", [], ["active"]),
}


def projection(name: str, src: str, key: str, more: list[str], states: list[str], system: str | None = None) -> str:
    fields = "\n".join(f"      {f}: text" for f in [key, *more])
    sets = "\n".join(f"        {f}: data.{f}" for f in [key, *more])
    return (f"  {name}:\n    description: {name}s, from {src}\n"
            f"    query: source == '{src}' and type == '{name}.changed'\n    key: [{key}]\n"
            + (f"    system: {system}\n" if system else "")
            + f"    fields:\n      state: {{values: [{', '.join(states)}]}}\n{fields}\n"
            f"    events:\n      changed:\n        when: \"true\"\n        state: data.state\n{sets}\n")


def model(shapes: dict = SHAPES, more: str = "", systems: dict | None = None, modelling: str = "") -> str:
    out = "name: shop\n" + (modelling or "")
    if systems:
        out += "systems:\n" + "".join(f"  {s}:\n    description: {d}\n" for s, d in systems.items())
    out += "projections:\n" + "".join(projection(n, *v) for n, v in shapes.items())
    return out + more


def events(shapes: dict = SHAPES, n: int = 3) -> list[dict]:
    """A few objects of each projection, the shared keys pointing at each other's: a volume's instance_id is an
    instance's, a target's elb its group's, a ticket's requester a user, an alert's incident an incident."""
    now = time.time() - 3600
    rows = []
    for i in range(n):
        vals = {"pod": f"web-{i}-abc", "rs": f"web-{i}-rs", "deployment": f"web-{i}", "hpa": f"web-{i}-hpa",
                "tg": f"tg-shop-{i}", "target": f"10.0.0.{i + 10}:80", "elb": f"app/shop-{i}/9f3",
                "instance_id": f"i-0a{i}f", "volume_id": f"vol-0b{i}e", "db_id": f"orders-db-{i}",
                "task_arn": f"arn:task/{i}x", "run_id": f"run-{i}-77", "rollout_id": f"ro-{i}-77", "commit": f"c0ffee{i}",
                "alert_id": f"al-{i}-1", "incident_id": f"inc-{i}-1", "ticket_id": f"t-{i}-100",
                "requester_id": f"u-{i}-5", "user_id": f"u-{i}-5", "organization_id": f"org-{i}-9"}
        for k, (src, key, more, states) in shapes.items():
            for j, s in enumerate(states[:2]):
                rows.append({"type": f"{k}.changed", "source": src, "at": now + i * 60 + j * 5 + list(shapes).index(k),
                             "data": {"state": s, **{f: vals.get(f, f"{f}-{i}-x") for f in [key, *more]}}})
    rows.sort(key=lambda r: r["at"])
    return rows


def project(d: Path, text: str) -> Project:
    d.mkdir(parents=True, exist_ok=True)
    (d / "ergostat.yaml").write_text(text)
    m = mdl.load(d)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def again(p: Project) -> Project:
    return Project(mdl.load(Path(p.model.path).parent))


def shop(tmp_path: Path, **kw) -> Project:
    p = project(tmp_path / "m", model(**kw))
    p.events.add_many(events(kw.get("shapes", SHAPES)))
    return p


def written(p: Project, raw: dict) -> Project:
    for f in raw["edit"]["files"]:
        e = ye.Edit.from_dict({k: v for k, v in f.items() if k != "diff"})
        Path(e.file).write_text(ye.apply(e))
    return again(p)


def top_requests(p: Project) -> list[dict]:
    rq.sync(p, coherence=False, extremes=False)
    return [r for r in rq.current(p) if r["code"] == sd.CODE]


# ---- the request

def test_a_projection_at_the_top_level_beside_others_is_a_request(tmp_path):
    p = shop(tmp_path)
    got = top_requests(p)
    assert {r["about"] for r in got} == {f"projections.{k}" for k in SHAPES}
    r = got[0]
    assert r["source"] == "systems" and r["tier"] == "rule" and rq.evidence_of(r) == f"request:{r['id']}"
    assert "top level" in r["says"] and "16 other projections" in r["says"]


def test_one_projection_alone_is_not_asked(tmp_path):
    p = project(tmp_path / "m", model({"instance": SHAPES["instance"]}))
    assert top_requests(p) == []
    p2 = project(tmp_path / "n", model({"instance": SHAPES["instance"], "volume": (*SHAPES["volume"], "machines")},
                                       systems={"machines": "the machines"}))
    assert [r["about"] for r in top_requests(p2)] == ["projections.instance"]   # one in a system: still more than one


# ---- the groupings

def test_the_groupings_of_a_shop_like_aws_sim(tmp_path):
    p = shop(tmp_path)
    got = sd.group(p, p.model.spec)
    groups = {tuple(sorted(g["members"])) for g in got["groups"]}
    assert groups == {("deployment", "hpa", "pod", "replica-set"), ("lb-target", "target-group"),
                      ("instance", "volume"), ("database",), ("task",), ("ci-run", "rollout"), ("alert", "incident"),
                      ("organization", "ticket", "user")}, groups
    assert got["weak"] == []
    taken = sd._taken(p.model.spec)
    names = {tuple(sorted(g["members"])): sd.name_of(p.model.spec, g, taken)[0] for g in got["groups"]}
    assert names[("deployment", "hpa", "pod", "replica-set")] == "k8s"          # the collector's word, all of its own
    assert names[("instance", "volume")] == "instances"                          # the projection the other names
    assert names[("database",)] == "databases" and names[("task",)] == "tasks"   # alone: named for its items
    assert names[("organization", "ticket", "user")] == "helpdesk"
    assert not any(n in ("group", "feed") or n.endswith("-feed") for n in names.values())
    iv = next(g for g in got["groups"] if set(g["members"]) == {"instance", "volume"})
    assert iv["hub"] == "instance" and any(x["how"] == "key" and "instance_id" in x["says"] for x in iv["links"])


def test_the_rule_tier_proposes_one_change_a_system_and_the_judge_passes_it(tmp_path):
    p = shop(tmp_path)
    reqs = top_requests(p)
    made, none = ru.propose(p, reqs, most=20)
    assert not none, none
    assert len(made) == 8
    raw = next(x for _, x in made if x["grouping"]["system"] == "instances")
    assert raw["kind"] == "structure" and set(raw["grouping"]["moved"]) == {"instance", "volume"}
    assert {e for r in raw["reasons"] for e in [r["evidence"]]} == \
        {rq.evidence_of(r) for r in reqs if r["about"] in ("projections.instance", "projections.volume")}
    text = "\n".join(x for f in raw["edit"]["files"] for h in f["hunks"] for x in h["new"])
    assert "  instances:" in text and "description:" in text and "system: instances" in text
    got = im.submit(p, "fixer", raw)
    assert got["status"] == "proposed", got
    out = jd.run(p, "judge")
    v = next(x for x in out["verdicts"] if x["id"] == got["id"])
    assert v["verdict"] == "passed", v
    x = pr.stored(p)[got["id"]]
    assert x["verdict"]["on"] == "systems" and "crosses" in x["verdict"]["why"] or "nothing" in x["verdict"]["why"]
    p = written(p, raw)
    spec = p.model.spec
    assert spec.items["instance"].system == spec.items["volume"].system == "instances"
    assert "instances" in spec.systems and "volume's instance_id names instance's items" in spec.systems["instances"]
    assert not {f"projections.{k}" for k in ("instance", "volume")} & {r["about"] for r in top_requests(p)}


def test_a_projection_already_in_a_system_is_never_moved_and_one_linked_to_it_joins(tmp_path):
    shapes = dict(SHAPES)
    shapes["instance"] = (*SHAPES["instance"], "fleet")
    p = project(tmp_path / "m", model(shapes, systems={"fleet": "the machines we run"}))
    p.events.add_many(events(SHAPES))
    got = sd.group(p, p.model.spec)
    g = next(g for g in got["groups"] if "volume" in g["members"])
    assert g["joins"] == "fleet" and g["new"] == ["volume"] and "instance" in g["members"]
    made, _ = sd.rule(p, p.model.spec, top_requests(p), most=20)
    raw = next(x for _, x in made if "volume" in x["grouping"]["moved"])
    assert raw["grouping"]["system"] == "fleet" and raw["grouping"]["moved"] == ["volume"]
    assert all("items.instance" != m for m in raw["parts"])                    # instance is not touched
    assert not any("instance" == x["grouping"].get("moved") for _, x in made)
    assert "projections.instance" not in {r["about"] for r in top_requests(p)}


CHAIN = """\
stocks:
  instances-pending: {unit: instances, system: instances, sensor: {projection: instance, state: pending}}
  instances-running: {unit: instances, system: instances, sensor: {projection: instance, state: running}}
  volumes-creating: {unit: volumes, sensor: {projection: volume, state: creating}}
flows:
  instances-pending-to-running: {from: instances-pending, to: instances-running, system: instances, sensor: {projection: instance, entering: running}}
  volumes-arrived: {to: volumes-creating, sensor: {projection: volume, entering: creating, from: outside}}
"""


def test_the_system_a_projections_chain_made_is_reused_and_its_top_level_parts_move(tmp_path):
    p = project(tmp_path / "m", model(more=CHAIN, systems={"instances": "the instances of projection instance, as "
                                                                        "stocks and flows"}))
    p.events.add_many(events())
    spec = p.model.spec
    assert sd.chain_system(spec, "instance") == "instances" and sd.chain_system(spec, "volume") is None
    made, _ = sd.rule(p, spec, top_requests(p), most=20)
    raw = next(x for _, x in made if "instance" in x["grouping"]["moved"])
    gr = raw["grouping"]
    assert gr["system"] == "instances" and gr["reused"] == "instances" and not gr["new"]
    assert "flow.volumes-arrived" in gr["parts"]                    # the volume's part at the top level moves with it
    assert "stock.instances-running" not in gr["parts"]             # already there
    got = im.submit(p, "fixer", raw)
    assert got["status"] == "proposed", got
    p = written(p, raw)
    spec = p.model.spec
    assert spec.flows["volumes-arrived"].system == "instances" and spec.items["volume"].system == "instances"
    assert "volume" in spec.systems["instances"]                    # described anew: it holds both now


def test_the_judges_scoring_fails_a_grouping_that_crosses_more_than_it_holds(tmp_path):
    text = model({"instance": SHAPES["instance"], "volume": SHAPES["volume"]}) + textwrap.dedent("""\
        stocks:
          running: {unit: instances, sensor: {projection: instance, state: running}}
          a: {unit: things}
          b: {unit: things}
        flows:
          f1: {from: a, to: running}
          f2: {from: b, to: running}
        """)
    p = project(tmp_path / "m", text)
    p.events.add_many(events({"instance": SHAPES["instance"], "volume": SHAPES["volume"]}))
    spec = p.model.spec
    by = {r["about"].removeprefix("projections."): r for r in top_requests(p)}
    g = {"members": ["instance"], "new": ["instance"], "joins": None, "hub": "instance", "links": []}
    raw = sd.change(p, spec, g, "instances", None, "test", by)
    assert {"stock.running", "flow.f1", "flow.f2"} <= set(raw["grouping"]["parts"])
    got = im.submit(p, "fixer", raw)
    assert got["status"] == "proposed", got
    verdict, why, ev = sd.judged(p, pr.stored(p)[got["id"]], spec)
    assert verdict == "failed" and "crosses more than it holds" in why, why
    assert ev["systems"]["instances"] == {"inside": 1, "crossing": 2}      # the sensor in; f1 and f2 reach a and b
    # the volume alone: nothing crosses it, so it passes
    g = {"members": ["volume"], "new": ["volume"], "joins": None, "hub": "volume", "links": []}
    got = im.submit(p, "fixer", sd.change(p, spec, g, "volumes", None, "test", by))
    verdict, why, ev = sd.judged(p, pr.stored(p)[got["id"]], spec)
    assert verdict == "passed" and "nothing crosses it" in why, why


def test_the_judge_fails_a_grouping_that_changes_the_dynamics(tmp_path):
    text = model({"instance": SHAPES["instance"], "volume": SHAPES["volume"]}) + textwrap.dedent("""\
        parameters:
          k:
            value: 2
        stocks:
          running: {unit: instances, sensor: {projection: instance, state: running}}
        flows:
          out:
            from: running
            equation: k * stock.running
        """)
    p = project(tmp_path / "m", text)
    p.events.add_many(events({"instance": SHAPES["instance"], "volume": SHAPES["volume"]}))
    spec = p.model.spec
    by = {r["about"].removeprefix("projections."): r for r in top_requests(p)}
    g = {"members": ["instance"], "new": ["instance"], "joins": None, "hub": "instance", "links": []}
    raw = sd.change(p, spec, g, "instances", None, "test", by)
    from ergostat.numbers.improve import _set
    more = _set(spec, {"part": "parameter.k", "set": {"value": 3}})
    f = raw["edit"]["files"][0]
    f["hunks"] = [h for h in f["hunks"] if "value:" not in "".join(h["old"])] + [
        {"line": h.line, "old": h.old, "new": h.new} for e in more for h in e.hunks]
    x = {**raw, "findings": {"new": []}}
    verdict, why, _ = sd.judged(p, x, spec)
    assert verdict == "failed" and "changes what the replay reads" in why, why


# ---- weak evidence: the AI tier

WEAK = {f"thing-{c}": ("bus-feed", f"{c}_id", [], ["new", "done"]) for c in "abcdefg"}


def test_weak_evidence_is_a_system_each_with_ai_off_and_the_ai_tiers_with_it_on(tmp_path):
    p = shop(tmp_path, shapes=WEAK)
    got = sd.group(p, p.model.spec, ai=False)
    assert sorted(len(g["members"]) for g in got["groups"]) == [1] * 7 and got["weak"] == []
    assert all(g["weak"] for g in got["groups"])
    got = sd.group(p, p.model.spec, ai=True)
    assert got["groups"] == [] and sorted(got["weak"]) == sorted(WEAK)
    made, none = sd.rule(p, p.model.spec, top_requests(p), ai=True)
    assert not made and len(none) == 7 and all(r.get("weak") for r, _ in none)
    assert "several groupings are possible" in none[0][1]


def fake_ai(tmp_path: Path, answer: str) -> str:
    f = tmp_path / "fake-claude"
    f.write_text("#!/usr/bin/env python3\nimport json, sys\nsys.stdin.read()\n"
                 f"print(json.dumps({{'result': {answer!r}, 'total_cost_usd': 0.001, 'usage': {{}}}}))\n")
    f.chmod(f.stat().st_mode | stat.S_IEXEC)
    return str(f)


def test_the_ai_tier_names_and_groups_the_weak_ones_through_the_same_checks(tmp_path, monkeypatch):
    p = shop(tmp_path, shapes=WEAK)
    answer = "\n".join([
        json.dumps({"system": {"name": "bus-north", "description": "the northern bus's things", "projections":
                               ["thing-a", "thing-b", "thing-c"]}}),
        json.dumps({"system": {"name": "group", "description": "x", "projections": ["thing-d"]}}),   # a word refused
        json.dumps({"system": {"name": "bus-south", "description": "the rest", "projections":
                               ["thing-d", "thing-e", "thing-f", "thing-g", "thing-a", "nope"]}}),   # not to place
        json.dumps({"system": {"name": "bus-south", "description": "the southern bus's things", "projections":
                               ["thing-d", "thing-e", "thing-f", "thing-g"]}})])
    monkeypatch.setenv("ERGOSTAT_AI", fake_ai(tmp_path, answer))
    reqs = top_requests(p)
    assert "## The evidence" in sd.brief(p, p.model.spec, sorted(WEAK)) and "bus-feed" in sd.brief(p, p.model.spec, sorted(WEAK))
    got = sd.ask(p, reqs, "haiku", timeout=30)
    assert got["cost"]["calls"] == 1 and not got["cannot"], got["cannot"]
    names = {x["grouping"]["system"]: x for x in got["proposals"]}
    assert set(names) == {"bus-north", "bus-south"}
    assert names["bus-north"]["grouping"]["by"] == "ai" and names["bus-north"]["grouping"]["description"] == \
        "the northern bus's things"
    text = "\n".join(x for f in names["bus-south"]["edit"]["files"] for h in f["hunks"] for x in h["new"])
    assert "the southern bus's things" in text
    sub = im.submit(p, "modeller", names["bus-north"])
    assert sub["status"] == "proposed", sub
    out = jd.run(p, "judge")
    assert next(v for v in out["verdicts"] if v["id"] == sub["id"])["verdict"] == "passed"


def test_an_ai_answer_that_places_nothing_says_why(tmp_path, monkeypatch):
    p = shop(tmp_path, shapes=WEAK)
    monkeypatch.setenv("ERGOSTAT_AI", fake_ai(tmp_path, json.dumps({"system": {"name": "misc", "projections": ["thing-a"]}})))
    got = sd.ask(p, top_requests(p), "haiku", timeout=30)
    assert not got["proposals"] and len(got["cannot"]) == 7
    assert "not a name in the model's words" in got["cannot"][0]["why"]


# ---- the request answered, end to end

def test_the_request_is_raised_proposed_and_answered(tmp_path):
    shapes = {k: SHAPES[k] for k in ("instance", "volume", "database")}
    p = shop(tmp_path, shapes=shapes, modelling="uses:\n  modelling:\n    use: modelling\n    with: {ai: false, accept: all}\n")
    got = rq.sync(p, coherence=False, extremes=False)
    mine = [r for r in rq.current(p) if r["code"] == sd.CODE]
    assert len(mine) == 3 and got["raised"] >= 3
    made, none = ru.propose(p, mine)
    assert len(made) == 2 and not none
    ids = [im.submit(p, "fixer", raw)["id"] for _, raw in made]
    rq.sync(p, coherence=False, extremes=False)
    assert {r["state"] for r in rq.stored(p).values() if r["code"] == sd.CODE} == {"proposed"}
    for _ in range(4):                                              # each written by policy, the next made again
        jd.run(p, "judge")
        p = again(p)
        rq.sync(p, coherence=False, extremes=False)
        left = [r for r in rq.waiting(p, ("open",)) if r["code"] == sd.CODE]
        if left:
            for _, raw in ru.propose(p, left)[0]:
                im.submit(p, "fixer", raw)
    spec = p.model.spec
    assert spec.items["instance"].system == spec.items["volume"].system == "instances"
    assert spec.items["database"].system == "databases"
    assert {r["state"] for r in rq.stored(p).values() if r["code"] == sd.CODE} == {"answered"}
    assert any(pr.stored(p)[i]["state"] == "accepted" for i in ids)


# ---- a drafted projection placed in a system

def test_the_drafter_places_a_new_projection_in_a_system(tmp_path):
    shapes = {"instance": (*SHAPES["instance"], "instances"), "database": (*SHAPES["database"], "databases")}
    p = project(tmp_path / "m", model(shapes, systems={"instances": "the instances", "databases": "the database"}))
    spec = p.model.spec
    body = textwrap.dedent("""\
        query: source == 'ebs-feed'
        key: [volume_id]
        fields:
          state: {values: [creating, in-use]}
          volume_id: text
          instance_id: text
        events:
          changed: {when: "true", state: data.state, volume_id: data.volume_id, instance_id: data.instance_id}
        """)
    got = sd.place(p, spec, "volume", body)
    assert got["system"] == "instances" and not got["new"] and "instance_id" in got["why"]
    lone = body.replace("instance_id", "owner_ref")
    got = sd.place(p, spec, "volume", lone)
    assert got == {"system": "volumes", "new": True, "why": got["why"]} and "of its own" in got["why"]
    from ergostat.numbers import unexplained as ux
    raw = ux.proposal_of(p, spec, {"name": "volume", "yaml": body, "requests": []})
    assert "system: instances" in raw["drafted"]["volume"]
    raw = ux.proposal_of(p, spec, {"name": "volume", "yaml": lone, "requests": []})
    text = "\n".join(x for f in raw["edit"]["files"] for h in f["hunks"] for x in h["new"])
    assert "system: volumes" in raw["drafted"]["volume"] and "  volumes:" in text
    p = written(p, raw)                                               # written, it loads: the volume in its own system
    assert p.model.spec.items["volume"].system == "volumes" and "volumes" in p.model.spec.systems
    p2 = project(tmp_path / "solo", "name: solo\n")
    assert sd.place(p2, p2.model.spec, "volume", body) is None        # the model's first projection: no system yet


def test_the_rule_tier_hands_weak_ones_on_and_the_ai_tiers_run_groups_them(tmp_path, monkeypatch, capsys):
    import io

    from ergostat.library.run import modelling as ml
    p = shop(tmp_path, shapes=WEAK, modelling="uses:\n  modelling:\n    use: modelling\n    with: {ai: true}\n")
    monkeypatch.setattr(ml, "project", lambda: p)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert rq.ai_tier(p.model.spec)
    assert len(top_requests(p)) == 7
    assert ml.rules([]) == 0
    held = [r for r in rq.current(p) if r["code"] == sd.CODE]
    assert {(r["state"], r["tier"]) for r in held} == {("held", "ai")}, held
    assert "several groupings are possible" in held[0]["why"]
    answer = json.dumps({"system": {"name": "bus", "description": "the bus's things", "projections":
                                    ["thing-a", "thing-b", "thing-c", "thing-d", "thing-e"]}})
    monkeypatch.setenv("ERGOSTAT_AI", fake_ai(tmp_path, answer))
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert ml.ai(["--daily", "5"]) == 0
    assert "1 systems proposed for 7 projections, 2 not placed" in capsys.readouterr().err
    rq.sync(p, coherence=False, extremes=False)
    st = {r["about"].removeprefix("projections."): r for r in rq.stored(p).values() if r["code"] == sd.CODE}
    assert {k for k, r in st.items() if r["state"] == "proposed"} == {"thing-a", "thing-b", "thing-c", "thing-d", "thing-e"}
    assert st["thing-f"]["state"] == "held" and "did not place it" in st["thing-f"]["why"]
    assert st["thing-f"]["tried"]["ai"] == 1 and st["thing-f"]["cost_usd"] > 0


def test_a_count_or_a_value_in_common_by_chance_is_no_key(tmp_path):
    """What aws-sim showed: a target group's request count equal to an organization's id, an alert's one service equal
    to an autoscaler's name. A number counts only in a field named as a key; a field names another's items only when
    two or more of its values, and half of them, are their ids."""
    assert sd._ident(617, "requests") is None and sd._ident(617, "organization_id") == "617" and sd._ident(1001, "run")
    p = project(tmp_path / "m", model({k: SHAPES[k] for k in ("instance", "volume", "database")}))
    known = {"instance": {"fields": {}, "first": {}, "ids": {"instance/i-1": 0.0, "i-1": 0.0, "i-2": 0.0},
                          "words": {}},
             "volume": {"fields": {}, "first": {}, "ids": {}, "words": {"attached_to": {"i-1", "i-2", "x"},
                                                                         "zone": {"i-1", "a", "b", "c", "d"}}},
             "database": {"fields": {}, "first": {}, "ids": {}, "words": {"service": {"i-2"}}}}
    got = sd.links(p, p.model.spec, ["instance", "volume", "database"], known)
    assert [(x["a"], x["b"], x["how"]) for x in got] == [("instance", "volume", "key")]
    assert "volume's attached_to names instance's items (2 of them" in got[0]["says"]
