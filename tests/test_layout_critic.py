"""The layout critic (ergostat/layout/critic.py, `ergostat check --layout`): each rule that votes finds what it should
on a page made to break it, names the panel and says what to do; what does not vote yet is said with weight 0; and the
colour findings are computed from the stylesheet's own tokens."""

from __future__ import annotations

from ergostat.layout import colour, critic

PAGE = {"title": "made to be found wanting", "variables": {"state": {"values": "none"}}, "panels": [
    {"id": "reader", "name": "Items in the state", "size": "full", "fit": True,
     "query": {"model": "$slice | items | where state = $state | show id, state | as table"}},
    {"id": "writer", "name": "States", "size": "s", "fit": True, "on": {"click": {"set": "state", "from": "state"}},
     "query": {"model": "$slice | states | show state, items, oldest | as table"}},
    {"id": "lanes", "name": "Runs", "size": "full", "on": {"click": {"set": "state", "from": "state"}},
     "query": {"model": "$slice | runs | as spans"}, "draw": {"lane": "block", "label": "state"}},
    {"id": "chart", "name": "Readings", "size": "s", "on": {"drag": "window"},
     "query": {"model": "$slice | stocks | as series"}},
]}


def report(width=1280):
    return critic.critique(PAGE, "made", width)


def rules(r, weight=1):
    return [f["rule"] for f in r["findings"] if f["weight"] == weight]


def test_a_reader_before_its_writer_is_found_and_named():
    r = report()
    f = next(f for f in r["findings"] if f["rule"] == "reading-order")
    assert f["panels"] == ["States", "Items in the state"] and "Move States above" in f["do"]


def test_a_form_that_drops_a_declared_gesture_is_found():
    # a third of 1280 is 405 px: a time chart there is a sparkline a series, which has no drag to set the window
    f = [f for f in report()["findings"] if f["rule"] == "target" and f["panels"] == ["Readings"]]
    assert f and "drag that sets the window" in f[0]["says"] and "whole from 420" in f[0]["do"]
    assert not [f for f in report(1600)["findings"] if f["rule"] == "target" and f["panels"] == ["Readings"]]


def test_lanes_under_24_px_are_too_small_to_click():
    says = [f["says"] for f in report()["findings"] if f["rule"] == "target" and "Runs" in f["panels"]]
    assert any("22 px" in s or "18 px" in s for s in says)


def test_a_writer_and_its_readers_spaced_like_everything_else_are_a_finding():
    f = [f for f in report()["findings"] if f["rule"] == "gap-ratio"]
    assert f and "States" in f[0]["panels"]


def test_red_and_amber_are_checked_on_the_stylesheet_s_tokens():
    t = colour.tokens()
    pr = colour.pair(t["light"], "bad", "warn")
    assert round(pr["deutan"][0], 1) == 3.5 and round(pr["normal"][0], 1) == 24.1      # the gap study's numbers
    assert round(abs(colour.apca(colour.rgb(t["dark"]["muted"]), colour.rgb(t["dark"]["bg"])))) == 47
    r = report()
    assert "machado" in rules(r) and "apca" in rules(r)


def test_what_does_not_vote_says_so():
    r = report()
    zero = [f for f in r["findings"] if f["weight"] == 0]
    assert {f["rule"] for f in zero} >= {"glance", "questions"}
    assert all("weight 0" in f["says"] or f["status"] == "inferred" for f in zero)
    assert all(critic.SOURCES[k][2] for k in critic.SOURCES)                   # every number says if it was checked


def test_the_pages_it_reads_are_ergostat_s_own():
    ps = critic.pages(["overview", "goals"])
    r = critic.critique(ps["goals"], "goals", 1280)
    assert r["panels"] and all(p["box"][2] > 0 for p in r["panels"])
    assert critic.said(r)


def test_a_page_as_the_solver_drew_it_is_read_with_its_spans_sections_and_gaps():
    drawn = [{**PAGE["panels"][1], "size": "c4"}, {"panel": "row", "id": "solver-by-writer", "title": "By States"},
             {**PAGE["panels"][0], "size": "c12", "inRow": "solver-by-writer"},
             {"panel": "row", "id": "solver-more", "title": "More on this page", "collapsed": True},
             {**PAGE["panels"][3], "size": "c12", "inRow": "solver-more"}]
    r = critic.critique({"drawn": drawn, "gap": {"column": 24, "row": 16, "group": 48}}, "made", 1280)
    boxes = {p["id"]: p["box"] for p in r["panels"]}
    assert set(boxes) == {"writer", "reader"}                      # (a folded row: its heading alone)
    assert boxes["reader"][2] > 3 * boxes["writer"][2]              # (c12 against c4)
    assert boxes["reader"][1] >= boxes["writer"][1] + boxes["writer"][3] + 48 + critic.ROW_HEAD - 1
    assert "reading-order" not in rules(r)
