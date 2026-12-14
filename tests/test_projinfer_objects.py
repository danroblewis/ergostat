"""The object-centric front end (projinfer/objects.py): objects from identifier values, name-blind."""

import random

from ergostat.numbers.projinfer import heal
from ergostat.numbers.projinfer import objects as ob


def _ev(evs, t, typ, data, src="feed"):
    evs.append({"id": f"e{len(evs)}", "time": t, "type": typ, "source": src, "data": data})


def _jobs(n=60, seed=1):
    """Jobs submitted, started, then rendered, failed or cancelled; slots named by every start."""
    rng = random.Random(seed)
    evs, t = [], 1.0e9
    for i in range(n):
        j = f"job-{i:04d}"
        _ev(evs, t, "job.submitted", {"job": j, "user": f"u{i % 4}", "frames": rng.randint(10, 90)})
        if i % 10 == 9:
            _ev(evs, t + 5, "job.cancelled", {"job": j})
        else:
            _ev(evs, t + 5, "job.started", {"job": j, "slot": f"slot-{i % 6:02d}"})
            _ev(evs, t + 40, "job.rendered" if i % 7 else "job.failed", {"job": j})
        t += 11
    return evs


def test_a_lifecycle_its_ends_and_typed_fields():
    d = ob.drafts(_jobs())
    job = next(x for x in d.values() if x["name"] == "job")
    assert {f[1] for f in job["families"]} == {"job.submitted", "job.started", "job.rendered", "job.failed",
                                               "job.cancelled"}
    assert set(job["finished"]) == {"rendered", "failed", "cancelled"}       # (said on the candidate, inferred)
    assert job["states"][0] == "submitted"
    assert "frames:\n    type: number" in job["variants"]["full"]
    assert "finished:" not in job["variants"]["full"]                         # (never declared: check's wait)


def test_a_number_local_to_a_container_is_a_composite_key_joining_families():
    """Issue numbers are counted in each repository: (repository, number) is the key, and a comment and a review on one
    number in one repository are the same object; numbers alone would merge two repositories' objects."""
    rng = random.Random(3)
    evs, t = [], 1.0e9
    for r in range(6):
        for n in range(1, 41):
            repo = f"org/repo{r}"
            num = 1000 + n * 7 + (r * 300 if r > 1 or n > 3 else 0)    # (two repositories share three numbers)
            pid = 10 ** 9 + r * 1000 + n
            _ev(evs, t, "PullRequestEvent", {"repo": repo, "action": "opened", "number": num,
                                             "pull_request": {"id": pid, "number": num}})
            for _ in range(rng.randint(1, 3)):
                t += 1
                _ev(evs, t, "IssueCommentEvent", {"repo": repo, "issue": {"id": pid + 5 * 10 ** 8, "number": num},
                                                  "comment": {"id": rng.randint(1, 10 ** 12)}})
            t += 1
            _ev(evs, t, "PullRequestEvent", {"repo": repo, "action": "closed", "number": num,
                                             "pull_request": {"id": pid, "number": num}})
            t += 3
    oc = ob.extract(evs)
    assert set(oc["comp"].values()) == {"data.repo"}
    d = ob.drafts(evs, oc)
    pr = [x for x in d.values() if any(f[1] == "PullRequestEvent" for f in x["families"]) and x["key"]]
    assert len(pr) == 1 and len(pr[0]["key"]) == 2
    assert {f[1] for f in pr[0]["families"]} == {"PullRequestEvent", "IssueCommentEvent"}
    assert pr[0]["items"] == 240                                              # (6 x 40: none merged across repos)


def test_a_polymorphic_reference_is_a_relation_never_membership():
    """Events naming pods and nodes (born in their own watches) are references to both, not one kind of them."""
    evs, t = [], 1.0e9
    for i in range(30):
        _ev(evs, t, "pod", {"uid": f"pod-uid-{i:03d}-aa{i}", "type": "ADDED", "node": f"node-{i % 3}"})
        _ev(evs, t + 1, "pod", {"uid": f"pod-uid-{i:03d}-aa{i}", "type": "MODIFIED", "node": f"node-{i % 3}"})
        _ev(evs, t + 2, "event", {"uid": f"ev-{i}", "about": f"pod-uid-{i:03d}-aa{i}", "reason": "Scheduled"})
        if i % 3 == 0:
            _ev(evs, t + 3, "event", {"uid": f"ev-n{i}", "about": f"node-uid-{i // 3:02d}-bb", "reason": "NodeReady"})
            _ev(evs, t + 3, "node", {"uid": f"node-uid-{i // 3:02d}-bb", "type": "ADDED"})
            _ev(evs, t + 4, "node", {"uid": f"node-uid-{i // 3:02d}-bb", "type": "DELETED"})
        if i % 3 == 0 and i:
            _ev(evs, t + 5, "pod", {"uid": f"pod-uid-{i - 3:03d}-aa{i - 3}", "type": "DELETED",
                                    "node": f"node-{(i - 3) % 3}"})
        t += 10
    oc = ob.extract(evs)
    assert ("feed/event", "data.about") in oc["poly"]
    assert oc["owner"].get("feed/event") is None
    assert heal.owned_by(evs, "feed", "event", {f"pod-uid-{i:03d}-aa{i}" for i in range(30)}, {}) is False
    assert heal.owned_by(evs, "feed", "pod", {f"pod-uid-{i:03d}-aa{i}" for i in range(30)}, {}) is True


def test_a_closed_list_only_when_it_stopped_growing():
    keys = {}
    assert ob.field_type(["a", "b"] * 20, keys, "T0")[0] == {"values": ["a", "b"]}
    assert ob.field_type([f"c{i}" for i in range(20)] * 2, keys, "T0")[0] == {"type": "text"}   # (still growing)
    assert ob.field_type(["a", "b"] * 20, keys, "T0", changing=True)[0] == {"type": "text"}
    assert ob.field_type(["k1", "k2"] * 5, {"T1": {"k1", "k2"}}, "T0") == (None, "T1")


def test_each_source_read_on_its_own_clock_unless_a_value_is_an_objects_attribute():
    from datetime import datetime, timezone

    def iso(x):
        return datetime.fromtimestamp(x, timezone.utc).isoformat()
    evs = []
    for i in range(40):
        at = 1.0e9 + 60 * i
        _ev(evs, at + 30, "batched", {"id": f"x{i}", "at": iso(at)})                  # (its own time, 30 s late)
        _ev(evs, at + 5, "snap", {"id": f"y{i % 4}", "created": iso(1.0e9 - 30 * 86400 + i % 4)})   # (created: recurs)
    clk = ob.clocks(evs)
    assert clk["feed/batched"]["clock"] == "data.at"
    assert clk["feed/snap"]["clock"] is None and clk["feed/snap"]["rejected"]


def test_a_composite_kinds_objects_are_known_by_their_item_keys():
    """heal.owned_by reads a materialization's keys as its items say them (``repository/number``): a family of another kind
    (builds, with ids of their own) is never added to a materialization keyed by (repository, number)."""
    rng = random.Random(3)
    evs, t, keys = [], 1.0e9, set()
    for r in range(6):
        for n in range(1, 41):
            repo = f"org/repo{r}"
            num = 1000 + n * 7 + (r * 300 if r > 1 or n > 3 else 0)    # (two repositories share three numbers)
            keys.add(f"{repo}/{num}")
            _ev(evs, t, "PullRequestEvent", {"repo": repo, "action": "opened", "number": num})
            for _ in range(rng.randint(1, 3)):
                t += 1
                _ev(evs, t, "IssueCommentEvent", {"repo": repo, "issue": {"number": num},
                                                  "comment": {"id": rng.randint(1, 10 ** 12)}})
            b = f"build-{r}-{n:03d}-x{rng.randint(1000, 9999)}"
            for k, s in enumerate(("queued", "running", "passed")):
                _ev(evs, t + 1 + k, "Build", {"build": b, "state": s})
            t += 1
            _ev(evs, t, "PullRequestEvent", {"repo": repo, "action": "closed", "number": num})
            t += 5
    assert heal.owned_by(evs, "feed", "IssueCommentEvent", keys, {}) is True
    assert heal.owned_by(evs, "feed", "Build", keys, {}) is False
