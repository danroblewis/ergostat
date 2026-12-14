"""The last layout each page was seen in (layoutmemory.py): an object of the built-in materialization ergostat.layout, one
a page, the latest placement kept for each band; an event is written only when the placement changed."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

from ergostat import layoutmemory as lm

from .test_saved_queries import project

WIDE = {"band": "wide", "shown": ["a", "b"], "folded": [], "order": ["a", "b"], "row": {"a": 0, "b": 0},
        "span": {"a": 6, "b": 6}, "fit": {}, "links": []}
NARROW = {**WIDE, "band": "narrow", "row": {"a": 0, "b": 1}, "span": {"a": 12, "b": 12}}


def seen_events(p):
    return p.events.query(n=None, type=lm.SEEN)


def test_a_pages_layout_is_an_object_the_latest_per_band(tmp_path):
    p = project(tmp_path)
    assert lm.LAYOUT in p.model.spec.items
    assert lm.seen(p, "/goal/*", "wide", WIDE, t=100.0)["written"]
    assert lm.seen(p, "/goal/*", "narrow", NARROW, t=110.0)["written"]
    moved = {**WIDE, "order": ["b", "a"]}
    assert lm.seen(p, "/goal/*", "wide", moved, t=120.0)["written"]
    got = lm.get(p, "/goal/*")
    assert got["page"] == "/goal/*" and got["wide"] == moved and got["narrow"] == NARROW and got["medium"] is None
    assert got["seen"] == 3 and got["last_seen"] == 120.0
    other = lm.get(p, "/goals")
    assert other == {"page": "/goals", "wide": None, "medium": None, "narrow": None, "seen": 0, "last_seen": None}


def test_nothing_is_written_when_the_placement_is_unchanged(tmp_path):
    p = project(tmp_path)
    assert lm.seen(p, "/", "wide", WIDE)["written"]
    n = len(seen_events(p))
    same = json.loads(json.dumps(dict(reversed(list(WIDE.items())))))   # the same, its keys in another order
    assert lm.seen(p, "/", "wide", same) == {"written": False, "id": lm.item_id("/")}
    assert len(seen_events(p)) == n and lm.get(p, "/")["seen"] == 1
    # the same placement in another band is a change to that band
    assert lm.seen(p, "/", "medium", WIDE)["written"]


def test_a_placement_too_large_or_malformed_is_refused(tmp_path):
    p = project(tmp_path)
    many = [f"p{i}" for i in range(lm.PANELS + 1)]
    for bad in ({**WIDE, "order": many}, {**WIDE, "span": {x: 1 for x in many}}, {**WIDE, "links": ["x" * (lm.BYTES + 100)]},
                [1, 2], {**WIDE, "order": "a"}):
        code, got = lm.post(_live(p), json.dumps({"page": "/", "band": "wide", "placement": bad}).encode())
        assert code == 400 and "placement" in got["error"], (bad, got)
    assert lm.post(_live(p), json.dumps({"page": "/", "band": "huge", "placement": WIDE}).encode())[0] == 400
    assert lm.post(_live(p), json.dumps({"page": "", "band": "wide", "placement": WIDE}).encode())[0] == 400
    assert not seen_events(p)


def _live(p):
    from ergostat.web.server import Live
    return Live(p)


def test_the_routes_read_and_write_a_pages_layout(tmp_path):
    from ergostat import web
    p = project(tmp_path)
    server, url = web.serve(p, 0)
    try:
        page = urllib.request.urlopen(url + "/goals").read().decode()
        token = page.split('name="ergostat-token" content="')[1].split('"')[0]

        def send(body):
            req = urllib.request.Request(url + "/api/layouts/seen", data=json.dumps(body).encode(), method="POST",
                                         headers={"X-Ergostat-Token": token, "Content-Type": "application/json"})
            return json.loads(urllib.request.urlopen(req).read())

        assert send({"page": "/goal/*", "band": "wide", "placement": WIDE})["written"] is True
        assert send({"page": "/goal/*", "band": "wide", "placement": WIDE})["written"] is False
        got = json.loads(urllib.request.urlopen(url + "/api/layouts?page=" + urllib.parse.quote("/goal/*")).read())
        assert got["page"] == "/goal/*" and got["wide"] == WIDE and got["narrow"] is None and got["seen"] == 1
    finally:
        server.shutdown()
        server.server_close()

