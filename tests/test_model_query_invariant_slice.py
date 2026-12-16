"""A draft check of a proposed invariant (docs/proposals/slice-invariant-audit.md; the owner, 2026-12-16, not decided):

    "All of our queries should be generic. It's a query against the whole entire system, until we filter it down
    (not to a particular type, but a subsystem that has less stuff in it, not converting types), and eventually into
    a rendering format." ... "operators not converting types, only managing filters and operations on a system,
    letting the final rendering specification determine the data shape."

So every step but ``as`` maps a slice to a slice; a narrowing step never grows structure, restriction or time; every
step takes ``all`` and a slice of many items and many materializations; the same pipeline renders ``as table`` and
``as graph``; a narrowing step can be appended anywhere before the rendering.

Generic over the parser's own step list (parse.STEPS), so a step added later is held to it without a change here.
Today's violators are listed by step and marked ``xfail(strict=True)``: the file passes today, and turns red when a
violator is fixed and keeps its mark, or when a NEW step violates (it is in no list). The lists are the audit's
inventory; change them with the audit."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from ergostat.modelquery.analyse import analyse
from ergostat.modelquery.parse import EXPAND, MEASURES, SAID, STEPS, parse

# ---- a step's words, where it needs some (Story 1's names: tests/fixtures/story1); the rest are the bare word
ARGS = {"connecting": "connecting stock.accepted-changes, goal.events-explained",
        "path": "path stock.accepted-changes to goal.events-explained", "around": "around stock.accepted-changes",
        "goal": "goal $goal", "loop": "loop B1", "item": "item $item", "about": "about $item",
        "materialization": "materialization task", "budget": "budget ai-daily",
        "keep": "keep stock.accepted-changes, goal.events-explained", "drop": "drop goals",
        "fold": "fold modelling", "open": "open modelling", "block": "block drafter", "system": "system chirp",
        "focus": "focus on (all | goals)", "scope": "scope loop:tasks-running-held", "follow": "follow runs",
        "field": "field did", "with": "with runs", "against": "against 1d ago", "where": "where kind = goal",
        "show": "show name", "sort": "sort name", "first": "first 3", "as": "as graph", "in": "in (all | goals)",
        "during": "during 1h", "since": "since start", "between": "between 2026-01-01 and 2030-01-01",
        **{m: f"{m} turns" for m in ("sum", "mean", "min", "max", "p50", "p90")}, "say": "say n = 1",
        "has": "has goal.events-explained", "lacks": "lacks goal.events-explained"}
RENDER = ("as",)
STEP_WORDS = [s for s in STEPS if s not in RENDER]

# ---- today's violators, each test's own list (the audit's inventory, section 3)
# converting: Slice → Rows. Every expand step, the aggregations and say.
CONVERTING = frozenset({*EXPAND, *MEASURES, *SAID})
# refuses a slice as wide as all, many materializations, or many items (one item, one materialization, items' rows,
# an Inbox entry, a group)
REFUSES_WIDER = frozenset({
    "stays", "spans", "follow", "field", "with",                               # rows of items only, never a slice
    "refused", "relations", "compare", "placed", "numbers", "buckets", "next", "blocking", "causes", "caused",
    "neighbours", "changes", "through",                                        # one item
    "assist", "questions",                                                     # one Inbox entry
    "fields", "moves", "kinds",                                                # one materialization
    "overlap", "shared",                                                       # a group of slices only
})
# its answer cannot be drawn both as a table and as a graph from the same pipeline (all | STEP | as table / as graph)
NOT_BOTH = frozenset(CONVERTING - {"moves", "neighbours", "associations", "through", "writers", "lineage", "scopes"}
                     | REFUSES_WIDER | {"against"})


def _mark(step: str, known: frozenset, what: str):
    return pytest.param(step, id=step, marks=pytest.mark.xfail(strict=True, reason=f"{step}: {what} (audit)")) \
        if step in known else pytest.param(step, id=step)


def _text(step: str) -> str:
    return ARGS.get(step, step)


# ---- 1. every step but as maps a slice to a slice (static: the analyser's type, no world)
@pytest.mark.parametrize("step", [_mark(s, CONVERTING, "converts a slice to rows") for s in STEP_WORDS])
def test_every_step_maps_a_slice_to_a_slice(step):
    got = analyse(None, f"all | {_text(step)}")
    assert not [d for d in got.errors if d.code == "parse"], f"{step}: add its words to ARGS ({got.errors[0].reason})"
    assert got.type == "slice", f"all | {_text(step)} gives {got.type}, not a slice: a new converting step"


# ---- 2. after any step, a narrowing step still applies: a structure (in), a time (during) and a noun
NARROWERS = ("in (all | goals)", "during 1h")


@pytest.mark.parametrize("step", [_mark(s, CONVERTING, "its rows take no narrowing step") for s in STEP_WORDS])
def test_a_narrowing_step_may_follow_every_step(step):
    for n in NARROWERS:
        got = analyse(None, f"all | {_text(step)} | {n}")
        assert not got.errors, f"all | {_text(step)} | {n}: {got.errors[0].reason}"


# ---- the world: Story 1, built once a worker, under a home of its own (tests/model_algebra/conftest.py)
@pytest.fixture(scope="session")
def story1(tmp_path_factory):
    from tests.model_algebra.conftest import session_home
    from tests.model_algebra.worlds import story1_world
    with session_home(tmp_path_factory):
        return story1_world(tmp_path_factory.mktemp("invariant-story1"))


def _ask(w, text: str) -> dict:
    from tests.model_algebra.adapter import outcome
    return outcome(text, w, written=True)


def _ids(w, text: str) -> set | None:
    from tests.model_algebra.adapter import Refused, ids, run
    try:
        return ids(run(text, w, written=True))
    except Refused:
        return None


# ---- 3. a narrowing step never grows structure, restriction or time
NARROWING = [s for s in STEP_WORDS if s not in CONVERTING and s not in ("show", "sort", "against", "fold", "open")]
CONTEXTS = ("all", "all | goals", "all | blocks", "all | materialization task")
TIME_DATA = ("during", "since", "between", "unexplained")


@pytest.mark.parametrize("step", NARROWING)
def test_a_narrowing_step_never_grows(story1, step):
    for c in CONTEXTS:
        if step in TIME_DATA:                       # (the window and the data: what the slice's events count)
            before, after = _ask(story1, f"{c} | events | as log"), _ask(story1, f"{c} | {_text(step)} | events | as log")
            assert after.get("total", 0) <= before.get("total", 0), (c, step, before, after)
            continue
        before, after = _ids(story1, f"{c} | as table"), _ids(story1, f"{c} | {_text(step)} | as table")
        if after is None or step == "shared":       # (refused: the next test's business)
            continue
        assert after <= before, f"{c} | {_text(step)} grew the slice by {sorted(after - before)[:5]}"


# ---- 4. every step takes all, many materializations and many items
# ((all; ergostat): every part, as all was before 2026-12-16: Story 1's own systems have one materialization)
WIDE = ("(all; ergostat)", "(all; ergostat) | materializations", "all | materialization task",
        "all | item in (all | materialization task | items | first 5)")
NAMES = re.compile(r"is not a (reading|field|column)")   # (a name these parts lack: not a refusal of width)


@pytest.mark.parametrize("step", [_mark(s, REFUSES_WIDER, "refuses a wider input") for s in STEP_WORDS])
def test_every_step_takes_a_wide_slice(story1, step):
    for c in WIDE:
        got = _ask(story1, f"{c} | {_text(step)} | as table")
        err = got.get("error") or ""
        assert not err or NAMES.search(err), f"{c} | {_text(step)}: {err[:200]}"


# ---- 5. the same pipeline renders as a table and as a graph: the rendering decides the shape
@pytest.mark.parametrize("step", [_mark(s, NOT_BOTH, "its rows have one shape") for s in STEP_WORDS])
def test_the_same_pipeline_renders_as_a_table_and_as_a_graph(story1, step):
    for shape in ("table", "graph"):
        # (every part, ergostat's own too, as all was before 2026-12-16; a group's own steps from all, as before)
        base = "all" if step in ("overlap", "shared") else "(all; ergostat)"
        got = _ask(story1, f"{base} | {_text(step)} | as {shape}")
        err = got.get("error") or ""
        assert not err or NAMES.search(err), f"{base} | {_text(step)} | as {shape}: {err[:200]}"


# ---- 6. the saved queries that convert before they render: a ratchet that only goes down
SAVED = Path(__file__).parent / "model_algebra" / "goldens" / "saved.json"
CONVERT_BEFORE_AS_TODAY = 176      # of the saved queries in goldens/saved.json (2026-12-16); lower it as they move


def _converts(text: str) -> bool:
    try:
        q = parse(text)
    except Exception:
        return False
    last = q.steps[-1] if q.steps else None
    head = text[:last.at[0]].rstrip().rstrip("|") if last is not None and last.name == "as" else text
    return str(analyse(None, head).type or "").startswith("rows")


def test_saved_queries_that_convert_before_rendering_never_grow():
    import json
    qs = [e["query"] for e in json.loads(SAVED.read_text(encoding="utf-8"))["queries"]]
    n = sum(_converts(q) for q in qs)
    assert n <= CONVERT_BEFORE_AS_TODAY, (f"{n} saved queries make rows before they render (was "
                                          f"{CONVERT_BEFORE_AS_TODAY}): a new one reduces to a table, not a slice")
    if n < CONVERT_BEFORE_AS_TODAY:
        pytest.fail(f"{n} now, fewer than {CONVERT_BEFORE_AS_TODAY}: lower CONVERT_BEFORE_AS_TODAY to {n}")
