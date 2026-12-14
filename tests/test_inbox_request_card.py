"""A held modelling request's Inbox card speaks plainly: what was found, what modelling tried and what became of it,
and buttons that say what they do; the finding and why it was held kept whole beneath."""

from ergostat.inbox import entries as en
from tests.test_coherence import DRAFTED, project

WHY = ("its change ergostat.model-change/61d4f208 was failed: worse near what it touches (stock.tasks-active): the "
       "scaled error rises by 2877% (bound 459% to 5295%; 0.0298 → 0.886) over 22m held out (65 readings)")


def _request(**more) -> dict:
    return {"id": "r1", "source": "coherence", "code": "arrival-not-modelled", "about": "stock.tasks-active",
            "state": "held", "tier": "ai", "change": "61d4f208", "why": WHY,
            "says": "stock tasks-active: 15 items of task arrived in active in the window (their first event), ...",
            "facts": {"items": 15, "materialization": "task", "state": "active", "stock": "tasks-active", "via": []}, **more}


def test_a_held_request_says_what_was_found_what_was_tried_and_what_each_button_does(tmp_path):
    p = project(tmp_path, DRAFTED)
    cs = {"61d4f208": ("failed", {"new_parts": ["flow.active-arriving"], "verdict": {
        "verdict": "failed", "pooled": {"before": 0.0298, "after": 0.886}}})}
    e = en._request_card(cs, p.model.spec, _request())
    assert e["title"] == "15 tasks first seen in active, but the diagram has no flow into tasks-active"
    assert e["waits"] == "modelling added a flow; the model got worse (error 0.03 → 0.89), so the judge refused it"
    assert e["details"][0]["says"].startswith("stock tasks-active: 15 items")          # the finding, whole
    assert e["details"][1] == {"check": "why held", "part": "", "says": WHY.split(": ", 1)[1]}
    labels = {b["verb"]: b["label"] for b in e["buttons"]}
    assert labels["deny"] == "Stop asking: dismissed until stock.tasks-active changes"
    own = en._request_card(cs, p.model.spec, _request(own="rule", tier="rule"))
    assert all("AI" not in b["label"] for b in own["buttons"])        # the rule tier's alone: never the AI's to try


def test_a_request_with_nothing_tried_says_why_modelling_cannot_decide_it(tmp_path):
    p = project(tmp_path, DRAFTED)
    e = en._request_card({}, p.model.spec, _request(change=None, why="no tier has a change for it: x", facts=None))
    assert e["title"] == "stock.tasks-active: arrival-not-modelled"
    assert e["waits"] == "modelling cannot decide it: no tier has a change for it"
