"""Golden answers: every query of docs/QUERYING.md (as tests/test_querying_doc.py reads them) and every saved model
query (saved.py: the page designs, presets, templates, dev/model, examples), answered on Story 1's fixture as today's
engine answers them (goldens/querying.json, goldens/saved.json; written by ``python -m tests.model_algebra.record``).

For each query:

- **as written** it answers as the golden says: the same today; under another engine the same when the design keeps
  it, and in the direction migration.verdict gives when the design changes it (``within``: a page shows less;
  ``beyond``; ``answers``: today's error answered; ``slice``: the bare slice; ``differs``: compared by hand);
- **rewritten** in the new words (spelling.rewrite, the migration's rules) it answers the same as written. Against
  today's engine the rewrite is spelled back first; one that cannot be, or relies on what today's language lacks
  (the singular's focus, 7.2), is xfail(strict) there, named by the golden's ``rewrite_today``."""

from __future__ import annotations

import pytest

from . import goldens as G
from . import known
from .adapter import is_current, outcome
from .record import querying_values
from .saved import bind, saved

QUERYING = G.load("querying")
SAVED = G.load("saved")


def _values(which: str, e: dict, w) -> dict:
    return querying_values(e["query"], w) if which == "querying" else bind(e["query"], w.values, e.get("page"), w.p.model.spec)


CASES = [("querying", e, G.ident(e, i)) for i, e in enumerate(QUERYING)] + \
        [("saved", e, G.ident(e, i)) for i, e in enumerate(SAVED)]


@pytest.mark.parametrize("which, e", [pytest.param(w, e, id=f"{w}-{i}") for w, e, i in CASES])
def test_a_query_answers_as_its_golden(story1, which, e):
    got = outcome(e["query"], story1, _values(which, e, story1), written=True)
    if not is_current() and e["query"] in known.ALGEBRA_GOLDENS:
        pytest.xfail(known.ALGEBRA_GOLDENS[e["query"]])
    how, why = G.judged(e, got, is_current())
    if how == "differs":
        pytest.skip(f"changed with no direction, compared by hand: {e['why']}")
    assert why is None, f"{e['query']}  [{how}; {e['why']}]: {why}"


def _rewrite_cases():
    out = []
    for w, e, i in CASES:
        if e["rewrite"] == e["query"]:
            continue
        marks = []
        if is_current() and e["rewrite_today"] != "same":
            marks.append(pytest.mark.xfail(reason=f"today: {e['rewrite_today']}", strict=True))
        out.append(pytest.param(w, e, id=f"{w}-{i}", marks=marks))
    return out


@pytest.mark.parametrize("which, e", _rewrite_cases())
def test_its_rewrite_answers_the_same(story1, which, e):
    """The migration's rewrite keeps the answer: a query in the new words answers what the old words did (16)."""
    got = outcome(e["rewrite"], story1, _values(which, e, story1))
    if not is_current() and any("focus" in r for r in e["rules"]):
        # a singular read through its focus (7.2, 16): the same rows, ids and series; the answer's part count is the
        # submodel's (as goal X | crossings always said), where the old where kept the one part (known.FOCUS_PARTS)
        got.pop("parts", None)
        e = {**e, "today": {k: v for k, v in e["today"].items() if k != "parts"}}
    if not is_current() and e["query"] in known.ALGEBRA_GOLDENS:
        pytest.xfail(known.ALGEBRA_GOLDENS[e["query"]])
    how, why = G.judged(e, got, is_current())
    if how == "differs":
        pytest.skip(f"changed with no direction, compared by hand: {e['why']}")
    assert why is None, f"{e['query']}\n  => {e['rewrite']}  ({', '.join(e['rules'])}): {why}"


def test_every_saved_query_has_its_golden():
    """A model query saved since the goldens were written is in the corpus once they are written again
    (python -m tests.model_algebra.record saved)."""
    have = {e["query"] for e in SAVED}
    new = sorted(q for q in saved() if q not in have)
    assert not new, f"{len(new)} saved model queries have no golden; run python -m tests.model_algebra.record saved: " \
                    f"{new[:5]}"


def test_the_corpus_counts():
    """What the corpus holds, so a shrinking corpus is seen: docs/QUERYING.md's queries, and the saved ones (the doc
    counted 261 at bdc68adb8; 258 distinct once whitespace is folded and the AI-model names are left out)."""
    assert len(QUERYING) >= 150
    assert len(SAVED) >= 250
