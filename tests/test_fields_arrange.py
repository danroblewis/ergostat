"""C8 ``arrange: shape``'s facts (docs/DESIGN-BIBLE.md C8): ``item I | items | fields`` tells each column its text's typical
length and words and a list's typical items across the materialization, whether it is the key, whether it is the loop's
bookkeeping (``about: process`` where the model says so, a counter folded from moves, a computed field reading only
those), and its section (``sections:``, display only, checked); the columns in the sections' order, then the model's."""

from __future__ import annotations

import time

import pytest

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.store import Project
from ergostat.web.server import Live

NOW = time.time()
MODEL = """\
name: arranged
materializations:
  question:
    query: type == 'q.asked'
    key: [question]
    fields:
      question: text
      asks: text
      leader: text
      seen: {type: integer, fold: add}
      open_n: {type: integer, from: "(seen or 0) - 1"}
      scores: map
      names: list
    events:
      asked:
        when: type == 'q.asked'
        question: data.question
        asks: data.asks
        leader: data.leader
        seen: 1
        scores: data.scores
        names: data.names
    sections:
      verdict: [leader, scores]
      words: [asks]
"""


@pytest.fixture(scope="module")
def arranged(tmp_path_factory):
    d = tmp_path_factory.mktemp("mq") / "arranged"
    d.mkdir()
    (d / "ergostat.yaml").write_text(MODEL)
    p = Project(mdl.load(d))
    for i, q in enumerate(["a", "b", "c"]):
        p.events.add("q.asked", data={"question": q, "asks": f"Does the thing number {i} help when the other thing runs long?",
                                      "leader": "x", "scores": {"x": 1, "y": 2},
                                      "names": [f"n{j}" for j in range(8)]}, at=NOW - 300 + i)
    return p, Live(p)


def columns(pl, item: str) -> dict:
    p, live = pl
    got = answer(live, p, "all | item $item | items | fields | as document", {"item": item}, NOW - 3600, NOW, 60,
                 time.monotonic() + 10, False)
    return {c["name"]: c for c in got["columns"]}, [c["name"] for c in got["columns"]]


def test_each_field_says_its_shape_facts(arranged):
    by, names = columns(arranged, "a")
    assert by["asks"]["length"] >= 60 and by["asks"]["words"] >= 6           # (typical over its objects: prose)
    assert by["leader"]["length"] == 1 and by["names"]["items"] == 8
    assert by["question"]["key"] is True and "key" not in by["asks"]
    assert by["seen"]["about"] == "process" and by["open_n"]["about"] == "process"   # (a counter; computed from it alone)
    assert "about" not in by["leader"]
    assert by["leader"]["section"] == "verdict" and by["leader"]["section_at"] == [0, 0]
    assert by["asks"]["section_at"] == [1, 0]
    assert names[:3] == ["leader", "scores", "asks"]                          # (its sections' fields first, in order)


def test_sections_are_checked(tmp_path):
    bad = MODEL.replace("words: [asks]", "words: [nothing]")
    d = tmp_path / "bad"
    d.mkdir()
    (d / "ergostat.yaml").write_text(bad)
    with pytest.raises(Exception, match="bad-sections|is not one of its fields"):
        mdl.load(d)
