"""The new constructs of docs/proposals/model-algebra.md (revision 4), table-driven on Story 1's fixture (held=True)
and one small built model (two systems whose materializations fold a known number of the same events, for overlap).

Each case is a query in the new words, asked as written, and what it must answer, said against a **reference** where
there is one: a query in words today's language and the new one both keep (``where kind = …`` is an alias for good,
D13), so the expectation holds whichever engine answers. Where the doc gives a number or a set, the case says it.

Against today's engine every case of a construct that does not exist yet is xfail(strict): it turns into a plain
pass as an engine grown in place lands it (then take ``new=True`` off that case's row, or the strict xfail fails).
Cases of steps today's language already has (``materialization P``, ``goal X``) are plain tests."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

import pytest

from . import known, spelling
from .adapter import Refused, Unsupported, World, essentials, ids, is_current, run


@dataclass
class Case:
    name: str
    query: str
    check: Callable                          # check(w, got) -> None (asserts); got is the answer or a Refused
    new: bool = True                         # a construct today's language lacks: xfail(strict) against it
    world: str = "story1"
    section: str = ""


def ask(w: World, text: str, values: dict | None = None):
    try:
        return run(text, w, values, written=True)
    except (Refused, Unsupported) as e:
        return e


def _ok(got, text=""):
    assert not isinstance(got, (Refused, Unsupported)), f"{text}: {getattr(got, 'reason', got)}"
    return got


# ---- the checks
def same(ref: str):
    def check(w, got):
        want = _ok(ask(w, ref), ref)
        a, b = essentials(_ok(got)), essentials(want)
        b.pop("parts", None), a.pop("parts", None)           # (the parts a step left: not what it answers)
        assert a == b, f"against {ref}"
    return check


def parts(*want: str):
    def check(w, got):
        assert ids(_ok(got)) == set(want)
    return check


def union(*refs: str):
    def check(w, got):
        want = set().union(*(ids(_ok(ask(w, r), r)) for r in refs))
        assert ids(_ok(got)) == want, f"the union of {refs}"
    return check


def intersection(a: str, b: str):
    def check(w, got):
        assert ids(_ok(got)) == ids(_ok(ask(w, a), a)) & ids(_ok(ask(w, b), b))
    return check


def difference(a: str, b: str):
    def check(w, got):
        assert ids(_ok(got)) == ids(_ok(ask(w, a), a)) - ids(_ok(ask(w, b), b))
    return check


def within(ref: str):
    def check(w, got):
        g, r = _ok(got), _ok(ask(w, ref), ref)
        if g.get("shape") == "log":
            assert (g.get("total") or 0) <= (r.get("total") or 0)
        else:
            assert ids(g) <= ids(r), sorted(map(str, ids(g) - ids(r)))[:8]
    return check


def total(cmp: str, ref: str | Callable):
    def check(w, got):
        g = _ok(got).get("total")
        r = ref(w) if callable(ref) else _ok(ask(w, ref), ref).get("total")
        assert {"=": g == r, ">": g > r, ">=": g >= r, "<=": g <= r, "<": g < r}[cmp], f"total {g} {cmp} {r}"
    return check


def refused(*words: str):
    def check(w, got):
        assert isinstance(got, Refused), f"answered: {essentials(got) if isinstance(got, dict) else got}"
        assert all(x in got.reason for x in words), got.reason
    return check


def answers(shape: str | None = None):
    def check(w, got):
        g = _ok(got)
        assert shape is None or g.get("shape") == shape, g.get("shape")
    return check


def both(*checks):
    def check(w, got):
        for c in checks:
            c(w, got)
    return check


# ---- oracles read from the record itself, not through the engine
def record_window(w: World) -> int:
    from ergostat import eventquery
    ix = eventquery.index_for(w.p.events)
    ix.catch_up()
    return len(ix.window(w.since, w.until) or set())


def record_unexplained(w: World) -> int:
    from ergostat import eventquery
    ix = eventquery.index_for(w.p.events)
    ix.catch_up()
    return len(ix.unexplained() & (ix.window(w.since, w.until) or set()))


def iso(t: float) -> str:
    return datetime.fromtimestamp(int(t), timezone.utc).strftime("%Y-%m-%dT%H:%M")


def fork_of(*alone: str):
    """``as (…)``: a fork, member i answering what ``alone[i]`` answers (L10)."""
    def check(w, got):
        g = _ok(got)
        assert g.get("shape") == "fork", g.get("shape")
        ms = g.get("members") or []
        assert len(ms) == len(alone)
        for m, a in zip(ms, alone, strict=True):
            want = essentials(_ok(ask(w, a), a))
            have = essentials(m)
            want.pop("parts", None), have.pop("parts", None)
            assert have == want, a
    return check


BOUNDS = {"parts": 50, "events": 50, "runs": 20, "readings": 12}


def bare(*sections: str, absent: tuple[str, ...] = ()):
    """No ``as``: the bare slice, its sections those named (12.2), each within its bound (12.3)."""
    def check(w, got):
        g = _ok(got)
        assert g.get("shape") == "slice", g.get("shape")
        have = {s.get("section"): s for s in g.get("sections") or []}
        assert set(sections) <= set(have), sorted(have)
        assert not set(absent) & set(have), sorted(set(absent) & set(have))
        order = ("dynamics", "control", "process", "parts", "items", "readings", "events", "runs")
        got = [order.index(s.get("section")) for s in g["sections"]]     # (items: once per materialization, 12.2)
        assert got == sorted(got), "the diagrams first, in 12.2's order"
        for name, most in BOUNDS.items():
            s = have.get(name)
            if s is not None:
                n = len(s.get("rows") or s.get("events") or s.get("series") or [])
                assert n <= most, f"{name}: {n} > {most}"
        for name in ("dynamics", "control"):
            s = have.get(name)
            if s is not None:
                assert len([n for n in s.get("nodes") or [] if not str(n.get("id")).startswith("term:")]) <= 400
    return check


G = "tasks-running-held"
# ---- section 21's checks: the aggregations against what the rows they summarise say
def _rows(got) -> tuple[list[str], list[list]]:
    g = _ok(got)
    return [c.get("name") if isinstance(c, dict) else c for c in g.get("columns") or []], g.get("rows") or []


def total_of(w, text: str) -> int:
    return _ok(ask(w, text), text).get("total")


def objects(k: str) -> Callable:
    """A materialization's items, as its part's reading counts them (the item index's count, never its 500 rows)."""
    def want(w):
        names, rows = _rows(ask(w, f"all | materializations | where name = {k} | show objects | as table"))
        return rows[0][names.index("objects")]
    return want


def in_window(w, text: str, column: str) -> int:
    names, rows = _rows(ask(w, text))
    k = names.index(column)
    return sum(1 for r in rows if r[k] is not None and w.since <= r[k] <= w.until)


def first_cell(want: Callable):
    def check(w, got):
        _names, rows = _rows(got)
        assert rows and rows[0][0] == want(w), (rows[:2], want(w))
    return check


def column_sum(column: str, want: Callable):
    def check(w, got):
        names, rows = _rows(got)
        assert sum(r[names.index(column)] or 0 for r in rows) == want(w), (rows[:6], want(w))
    return check


def series_sum(want: Callable):
    def check(w, got):
        g = _ok(got)
        assert g.get("shape") == "series", g.get("shape")
        assert sum(v or 0 for s in g["series"] for v in s["values"]) == want(w)
    return check


def kinds_counted():
    def check(w, got):
        names, rows = _rows(got)
        kn, kr = _rows(ask(w, "all | materialization task | kinds | as table"))
        want = {r[kn.index("kind")]: r[kn.index("events")] for r in kr if r[kn.index("events")]}
        assert {r[0]: r[1] for r in rows} == want
    return check


def columns_are(*want: str):
    def check(w, got):
        names, _rows_ = _rows(got)
        assert names == list(want), names
    return check


def cell(column: str, value):
    def check(w, got):
        names, rows = _rows(got)
        assert rows and rows[0][names.index(column)] == value, rows[:2]
    return check


def document_is(want: dict):
    def check(w, got):
        assert _ok(got).get("value") == want, got.get("value")
    return check


def document_counts(refs: dict):
    def check(w, got):
        v = _ok(got).get("value") or {}
        assert v == {k: len(ids(_ok(ask(w, r), r))) for k, r in refs.items()}, v
    return check


def no_rows():
    def check(w, got):
        assert _ok(got).get("rows") == [], got.get("rows")
    return check


def same_count(ref: str):
    def check(w, got):
        assert len(_ok(got).get("rows") or []) == len(_ok(ask(w, ref), ref).get("rows") or [])
    return check


def total_sum(*refs: str):
    def check(w, got):
        assert _ok(got).get("total") == sum(total_of(w, r) for r in refs)
    return check



CASES: list[Case] = [
    # ---- 7.1, 7.3: plural nouns, and the property words after them (D12)
    Case("noun goals", "all | goals | as table", same("all | where kind = goal | as table"), section="7.1"),
    Case("noun list", "all | stocks, flows | as table", same("all | where kind in (stock, flow) | as table"),
         section="7.1"),
    Case("noun after a system", "chirp | stocks | as table", same("chirp | where kind = stock | as table"),
         section="7.1"),
    Case("quality: a state", "all | goals stuck | as table",
         same("all | where kind = goal and state = stuck | as table"), section="7.3"),
    Case("quality: two states", "all | goals stuck, correcting | as table",
         same("all | where kind = goal and state in (stuck, correcting) | as table"), section="7.3"),
    Case("quality: a rung", "all | blocks ai | as table", same("all | where kind = block and rung = ai | as table"),
         section="7.3"),
    Case("qualities in sequence", "all | blocks ai failing | show name, failing | as table",
         same("all | where kind = block and rung = ai and failing | show name, failing | as table"), section="7.3"),
    Case("quality: not", "all | materializations not internal | as table",
         same("all | where kind = materialization and not internal | as table"), section="7.3"),
    Case("quality: in a system", "all | blocks in $system | as table",
         same("all | where kind = block and scope = $system | as table"), section="7.3"),
    Case("drop a quality", "all | drop internal | as table", same("all | drop where internal | as table"),
         section="7.5"),
    Case("drop a noun with its quality", "all | goals | drop goals met | as table",
         same("all | where kind = goal | drop where kind = goal and state = met | as table"), section="20.1"),
    Case("where kind stays an alias", "all | where kind = goal | as table", same("all | goals | as table"),
         section="7.4, D13"),
    # ---- 7.2: singulars, and the focus
    Case("system S", "all | system tasks | as table", same("all | where in tasks | as table"), section="7.2, D5"),
    Case("system S, a box's inside", "all | system modelling | goals | as table",
         same("all | where in modelling and kind = goal | as table"), section="7.2"),
    Case("materialization P (today)", "all | materialization task | as table", lambda w, g: _ok(g) and None
         if len(ids(g)) == 20 else pytest.fail(f"{len(ids(g))} parts, the doc's 20"), new=False, section="7.2"),
    Case("goal X (today)", f"all | goal {G} | as table", lambda w, g: None if len(ids(_ok(g))) == 9 else
         pytest.fail(f"{len(ids(g))} parts, the doc's 9"), new=False, section="4.3"),
    Case("block B: the block and the roles it fills", "all | block stopper | as table",
         same("all | around block.stopper within 1 along fills | as table"), section="7.2, D14"),
    Case("block B's runs", "all | block stopper | runs | as table", same("all | keep block.stopper | runs | as table"),
         section="7.2"),
    Case("the focus: a singular's one-row answer", f"all | goal {G} | show state, keeps | as document",
         same(f"all | where kind = goal and name = {G} | show state, keeps | as document"), new=False,
         section="7.2, 12.6"),
    Case("the focus, for a table of its own row", "all | materialization $materialization | show name, title | as table",
         same("all | where kind = materialization and name = $materialization | show name, title | as table"),
         section="7.5 (the 5 saved tables)"),
    # ---- 6.2, D2: loops through, feedback
    Case("feedback lists loops", "$system | feedback | as table", same("$system | loops | as table"), section="D2"),
    Case("loops through, from all", "all | loops through stock.tasks-running | as control",
         same("all | keep stock.tasks-running | loops | as control"), section="6.2"),
    Case("loops through narrows", "all | goal tasks-provisioning-held | loops through stock.tasks-running | as table",
         within("all | goal tasks-provisioning-held | as table"), section="6.2"),
    Case("loops through a sub-query", f"all | loops through (all | goal {G}) | as table",
         within("all | as table"), section="6.2"),
    # ---- 5.4: the steps that do not fit today, fitted
    Case("keep after a narrowing: empty, no error", f"all | goal {G} | keep stock.tasks-pending | as table",
         lambda w, g: None if ids(_ok(g)) == set() else pytest.fail(sorted(ids(g))), section="5.4 item 3"),
    Case("first on a slice stays a slice", "all | goals | sort name | first 2 | as control",
         lambda w, g: None if len(_ok(g).get("rows") or []) <= 2 else pytest.fail("more than 2 loops"),
         section="5.4 item 2"),
    Case("costs narrows to the slice", f"all | goal {G} | costs | as table",
         lambda w, g: None if {r[0] for r in _ok(g).get("rows") or []} <= {"stopper", "keep-tasks-running-held"}
         else pytest.fail(sorted({r[0] for r in g["rows"]})), section="5.4 item 4"),
    Case("a goal's events include its items' events", f"all | goal {G} | events | as log",
         total(">", f"all | goal {G} | keep block.stopper, block.keep-tasks-running-held | events | as log"),
         section="4.3, D3"),
    Case("where via = block keeps the blocks' own", f"all | goal {G} | events | where via = block | as log",
         total("=", f"all | goal {G} | keep block.stopper, block.keep-tasks-running-held | events | as log"),
         section="4.3"),
    Case("all covers every event", "all | events | as log", total("=", record_window), section="4.5"),
    Case("item X narrows the restriction", "all | item $item | events | as log",
         total("=", "all | item $item | items | events | as log"), section="4.7"),
    Case("readers takes several items", "all | materialization task | items | where state = running | readers | as table",
         answers("table"), section="5.4 item 7"),
    Case("as process draws every materialization all covers", "all | as process",
         lambda w, g: None if set(_ok(g).get("materializations") and [p if isinstance(p, str) else p.get("name")
                                                                  for p in g["materializations"]]) >=
         {r.split(".", 1)[1] for r in ids(_ok(ask(w, "all | materializations not internal | as table")))}
         else pytest.fail("a materialization left out"), section="5.4 item 8"),
    Case("all | as dynamics is opened", "all | as dynamics",
         lambda w, g: None if not any(n.get("kind") == "system" for n in _ok(g).get("nodes") or [])
         else pytest.fail("a system drawn as a box"), section="5.4 item 9"),
    Case("fold folds it again", "(all; ergostat) | fold modelling | as dynamics",
         lambda w, g: None if any(n.get("kind") == "system" for n in _ok(g).get("nodes") or [])
         else pytest.fail("modelling not folded"), new=False, section="5.4 item 9"),
    # ---- 9.1, 9.2: groups at the start
    Case("a group of two goals' loops", f"(all | goal {G}; all | goal tasks-provisioning-held) | as table",
         union(f"all | goal {G} | as table", "all | goal tasks-provisioning-held | as table"), section="9.1"),
    Case("a group on lines", f"(\n  all | goal {G}\n  all | goal tasks-provisioning-held\n) | as table",
         same(f"(all | goal {G}; all | goal tasks-provisioning-held) | as table"), section="9.2"),
    Case("a group whose members continue on lines", "(\n  tasks\n    | goals\n  modelling\n    | goal events-explained\n"
         ") | as table", union("tasks | where kind = goal | as table", "modelling | goal events-explained | as table"),
         section="9.2"),
    Case("a system and a loop beside it", "(tasks; modelling | goal events-explained) | as control",
         lambda w, g: None if {"events-explained"} <= {r.get("goal") for r in _ok(g).get("rows") or []}
         else pytest.fail("the loop beside it is not drawn"), section="9.1"),
    Case("groups nest", "(all | goal tasks-running-held; (all | goal tasks-provisioning-held; all | goal model-fits))"
         " | as table", same("(all | goal tasks-running-held; all | goal tasks-provisioning-held; all | goal model-fits)"
                             " | as table"), section="9.6"),
    Case("a pipe after a group applies to the union", f"(all | goal {G}; ergostat | goal model-fits) | goals | as table",
         parts(f"goal.{G}", "goal.model-fits"), section="9.6"),
    Case("a member with a conversion is refused", f"(all | goal {G} | items; tasks) | as table",
         refused("slice"), section="9.6"),
    Case("a time step in a member is refused", "(all | during 1h; tasks) | as table", refused("time"),
         section="9.6"),
    # ---- 9.3: intersection and difference
    Case("in (…)", "all | drop internal | in (all | system tasks) | as table",
         intersection("all | drop where internal | as table", "all | where in tasks | as table"), section="9.3"),
    Case("drop (…)", "all | goals | drop (all | system modelling) | as table",
         difference("all | where kind = goal | as table", "all | where in modelling | as table"), section="9.3"),
    Case("drop (…) is goals | drop where in", "all | goals | drop (all | system modelling) | as table",
         same("all | where kind = goal | drop where in modelling | as table"), section="9.3"),
    # ---- 9.7: groups after a pipe, OR filters (D9)
    Case("an OR of qualities", "all | goals | (stuck; met) | as table",
         same("all | where kind = goal and state in (stuck, met) | as table"), section="9.7"),
    Case("an OR the words cannot say", "all | blocks | (ai; failing) | show name, rung | as table",
         same("all | where kind = block and (rung = ai or failing) | show name, rung | as table"), section="9.7"),
    Case("a group after a pipe distributes", f"all | ({'goal ' + G}; goal tasks-provisioning-held) | as table",
         union(f"all | goal {G} | as table", "all | goal tasks-provisioning-held | as table"), section="9.7, L9"),
    Case("two groups, the owner's example", "(\n  tasks\n  goals\n) | (\n  goal tasks-running-held\n  stocks\n) | "
         "as table", lambda w, g: _ok(g) and None, section="9.7"),
    Case("a mixed group is refused", "all | (goals; as control)", refused("as ("), section="9.7"),
    Case("a group of conversions is refused", "all | (items; runs)", refused("slices"), section="9.7"),
    # ---- 9.4: sub-queries, semi-joins
    Case("goal in (…)", "all | goal in (all | goals stuck) | as table",
         lambda w, g: union(*[f"all | goal {x[5:]} | as table" for x in
                              sorted(ids(_ok(ask(w, "all | where kind = goal and state = stuck | as table"))))])(w, g),
         section="9.4"),
    Case("goal in (readers)", "all | goal in (all | materialization task | readers | goals) | as table",
         lambda w, g: union(*[f"all | goal {x[5:]} | as table" for x in sorted(ids(_ok(ask(
             w, "all | materialization task | readers | where kind = goal | as table"))))])(w, g), section="9.4"),
    Case("the owner's sub-query", "all | goal in (all | materialization task | items | where state = running | readers "
         "| goals) | as control", answers("control"), section="9.4"),
    Case("item in (…)", "all | item in (all | materialization task | items | where state = running | first 3) | events"
         " | as log", answers("log"), section="9.4"),
    Case("goal X, Y", f"all | goal {G}, tasks-provisioning-held | as table",
         union(f"all | goal {G} | as table", "all | goal tasks-provisioning-held | as table"), section="9.4"),
    # ---- 9.8: as (…), the fork (D10)
    Case("a fork of two renderings", f"all | goal {G} | as (control; dynamics)",
         fork_of(f"all | goal {G} | as control", f"all | goal {G} | as dynamics"), section="9.8, L10"),
    Case("a fork with conversions", f"all | goal {G} | as (control; items | table; events | first 20 | log)",
         fork_of(f"all | goal {G} | as control", f"all | goal {G} | items | as table",
                 f"all | goal {G} | events | first 20 | as log"), section="9.8"),
    Case("a fork on lines", f"all | goal {G} | as (\n  control\n  dynamics\n)",
         same(f"all | goal {G} | as (control; dynamics)"), section="9.8"),
    # ---- 11: time (D7)
    Case("during narrows the window", "all | events | during 5m | as log", total("<=", "all | events | as log"),
         section="11"),
    Case("a later time step is clipped, never grown", "all | events | during 5m | during 1h | as log",
         total("=", "all | events | during 5m | as log"), section="11, L1"),
    Case("since start replaces the page's window", "all | events | since start | as log",
         total(">=", "all | events | as log"), section="11"),
    Case("between", "all | events | between {a} and {b} | as log", total("<=", "all | events | as log"),
         section="11"),
    Case("as of: today's model over the data as it was", "all | as of {a} | goals | as table",
         same("all | where kind = goal | as table"), section="11, D7"),
    Case("as of before as", "all | as of {a} | goal tasks-running-held | as control", answers("control"),
         section="11"),
    Case("a time step after a conversion is refused", "all | materialization task | items | during 1h | as table",
         refused("time"), section="11"),
    # ---- 10: coverage as an algebra
    Case("unexplained: the residual", "all | unexplained | events | as log", total("=", record_unexplained),
         section="10.2"),
    Case("unexplained within a system", "tasks | unexplained | events | as log",
         total("<=", "all | unexplained | events | as log"), section="10.2"),
    Case("unexplained series", "all | unexplained | as series", answers("series"), section="10.2"),
    Case("overlap, a row a sign", "(tasks; modelling) | overlap | as table",
         lambda w, g: None if len(_ok(g).get("rows") or []) == 5 else pytest.fail(f"{len(g.get('rows') or [])} rows"),
         section="10.3, D15"),
    Case("shared narrows", "(tasks; modelling) | shared | as table", within("(tasks; modelling) | as table"),
         section="10.3"),
    Case("shared events", "(tasks; modelling) | shared | events | as log", answers("log"), section="10.3"),
    Case("overlap counts the events two materializations fold", "(a; b) | overlap | as table",
         lambda w, g: _overlap_counts(w, g), world="twins", section="10.3, 10.5, phase 6"),
    # ---- 12: no as, the bare slice (D8)
    Case("a bare goal", f"all | goal {G}", bare("control", "dynamics", "parts", "runs", "events"), section="12.2"),
    Case("a bare all", "all", bare("dynamics", "control", "process", "parts", "items", "readings", "events", "runs"),
         section="12.2"),
    Case("a bare slice with no materialization has no process", "all | keep block.stopper",
         bare("parts", "runs", absent=("process", "items")), section="12.2"),
    Case("the bare slice's parts are bounded", "all",
         lambda w, g: None if any(s.get("section") == "parts" and s.get("total") == 64 and len(s.get("rows")) == 50
                                  for s in _ok(g).get("sections") or []) else pytest.fail("not 'first 50 of 64'"),
         section="12.3"),
    # ---- 9.9, D11: against, a slice with itself at another time (the run began 900 s ago: 10m ago differs)
    Case("against: a table keyed by id, now, then and change", "all | goals | show state | against 10m ago | as table",
         lambda w, g: _against_table(w, g), section="9.9, D11"),
    Case("against: the earlier window overlaid, time-shifted", "all | stocks | against 10m ago | as series",
         lambda w, g: _against_series(g), section="9.9, D11"),
    Case("against: one drawing, its changes marked", f"all | goal {G} | against 10m ago | as control",
         lambda w, g: _against_drawing(w, g), section="9.9, D11"),
    Case("against needs a rendering", "all | goals | against 1d ago", refused("against draws one rendering"),
         section="9.9"),
    Case("against two slices waits", "all | goals | against (all | stocks) | as table",
         refused("against (Q), two slices at one time, is a later phase"), section="9.9"),
    # ---- 4.5, 5.4 item 4: all covers all the data, a consumer the model no longer has too
    Case("all's costs keep a block that is gone", "all | costs | as table",
         lambda w, g: _cost_names(g, {"feed-x", "gone"}), world="twins", section="4.5, 5.4 item 4"),
    Case("the top level's costs keep a block that is gone", "$system | costs | as table",
         lambda w, g: _cost_names(g, {"feed-x", "gone"}), world="twins", section="4.5, 5.4 item 4"),
    Case("a system's costs hold only what it covers", "a | costs | as table",
         lambda w, g: _cost_names(g, {"feed-x"}), world="twins", section="5.4 item 4"),
    # ---- 21: aggregates and the remaining gaps (approved 2026-12-04)
    Case("A1 count is the total", "all | materialization task | items | count | as table",
         first_cell(objects("task")), section="21.2"),
    Case("A2 counts by a column add up to the count", "all | materialization task | items | count by state | as table",
         column_sum("count", objects("task")), section="21.2"),
    Case("A2 counted over the rows read add up too", "all | blocks | runs | count by outcome | as table",
         column_sum("count", lambda w: total_of(w, "all | blocks | runs | as table")), section="21.2"),
    Case("A3 counts by time add up to the rows in the window", "all | blocks | runs | count by time | as table",
         column_sum("count", lambda w: in_window(w, "all | blocks | runs | show started | as table", "started")),
         section="21.2"),
    Case("a sum by a group", "all | blocks | runs | count, sum cost by block | as table",
         both(answers("table"), columns_are("block", "count", "sum cost")), section="21.2"),
    Case("events by kind: the count table", "all | materialization task | events | count by kind | as table",
         kinds_counted(), section="21.2"),
    Case("count by time drawn as series", "all | blocks | runs | count by time, outcome | as series",
         series_sum(lambda w: in_window(w, "all | blocks | runs | show started | as table", "started")),
         section="21.6"),
    Case("a slice's parts counted by kind", "chirp | count by kind | as table",
         column_sum("count", lambda w: total_of(w, "chirp | as table")), section="21.2"),
    Case("say: one row of words", "all | say name = Overview, level = 1 | as document",
         document_is({"name": "Overview", "level": 1}), section="21.3"),
    Case("say: a variable's words, and its none", "all | say name = \"{$system or every system}: its loops\" | as document",
         document_is({"name": "chirp: its loops"}), section="21.3"),
    Case("say: counts of the input's parts", "chirp | say stocks = count (stocks), goals = count (goals) | as document",
         document_counts({"stocks": "chirp | stocks | as table", "goals": "chirp | goals | as table"}), section="21.3"),
    Case("has: the slice whole", "(all; ergostat) | has block.drafter | goals | as table",
         same("(all; ergostat) | goals | as table"),
         section="21.4"),
    Case("lacks: nothing when it is there", "(all; ergostat) | lacks block.drafter | say says = off | as table", no_rows(),
         section="21.4"),
    Case("lacks a part the model has not", "all | lacks block.nothing-of-the-kind | goals | as table",
         same("all | goals | as table"), section="21.4"),
    Case("has (Q): a sub-query answering any", "all | has (goals stuck) | stocks | as table",
         same("all | stocks | as table"), section="21.4"),
    Case("moved: an item's every move", "all | item $item | items | moved | as table",
         same_count("all | item $item | items | stays | as table"), section="21.5"),
    Case("moved, a where asked of the index", "all | materialization task | moved | where from = none | count | as table",
         first_cell(lambda w: total_of(w, "all | materialization task | moved | where from = none | as table")),
         section="21.5"),
    Case("moved summed by time, pushed down", "all | materialization task | moved | sum arrived | as table",
         first_cell(lambda w: total_of(w, "all | materialization task | moved | where from = none | as table")),
         section="21.5"),
    Case("a key inside a field as a column", "all | materialization ergostat.model-change | items | show review.verdict | as table",
         columns_are("id", "review.verdict"), section="21.7"),
    Case("the id pattern of a materialization keyed by its fields",
         "all | materializations | where name = task | show id pattern | as table", cell("id pattern", "task/*"),
         section="21.8"),
    Case("a union of rows of one kind", "(all | inbox; all | inbox | where state = waiting) | as table",
         total_sum("all | inbox | as table", "all | inbox | where state = waiting | as table"), section="21.10"),
    Case("a union's via only when named", "(all | blocks ai; all | materializations) | show name | as table",
         columns_are("id", "name"), section="21.10"),
    Case("a union's via when named", "(all | blocks ai; all | materializations) | show name, via | as table",
         columns_are("id", "name", "via"), section="21.10"),
    Case("a union of different rows is refused", "(all | inbox; all | blocks | runs) | as table",
         refused("one kind"), section="21.10"),
]


def _against_table(w, got) -> None:
    g = _ok(got)
    names = [c["name"] for c in g["columns"]]
    assert names == ["id", "state", "state then", "change"], names
    now = _ok(ask(w, "all | goals | show state | as table"))
    assert [r[0] for r in g["rows"]] == [r[0] for r in now["rows"]]
    assert all(r[-1] in ("", "added", "removed") or str(r[-1]).startswith("changed: ") for r in g["rows"])
    assert all((r[-1] == "") == (r[1] == r[2]) for r in g["rows"]), g["rows"]


def _against_series(got) -> None:
    g = _ok(got)
    now = [s for s in g["series"] if s.get("against") == "now"]
    then = [s for s in g["series"] if s.get("against") == "then"]
    assert now and len(then) == len(now) and all(s["name"].endswith("(10m ago)") for s in then)
    assert all(len(s["values"]) == len(g["times"]) for s in g["series"])
    # (the run began 900 s ago: 10 minutes earlier, the window's first part holds no reading yet)
    assert any(t["values"][i] is None and n["values"][i] is not None for n, t in zip(now, then)
               for i in range(len(g["times"]))), "the earlier window differs nowhere"


def _against_drawing(w, got) -> None:
    g = _ok(got)
    now = _ok(ask(w, f"all | goal {G} | as control"))
    assert [n["id"] for n in g["nodes"]] == [n["id"] for n in now["nodes"]]
    assert g["against"]["added"] == [] and g["against"]["removed"] == []     # (today's model, at both times)
    assert "loops" in g["against"]


def _cost_names(got, want: set) -> None:
    rows = _ok(got).get("rows") or []
    assert {r[0] for r in rows} == want, rows

# the twins model: two systems, each with a materialization; b's also takes a's events, so they share exactly N of them
TWINS = """\
name: twins
systems:
  a: {description: the first}
  b: {description: the second}
materializations:
  pa:
    query: key.startswith('x/')
    fields: {state: {values: [new, done]}}
    events: {moved: {when: "type == 'x.moved'", '...': data}}
  pb:
    query: key.startswith('x/') or key.startswith('y/')
    fields: {state: {values: [new, done]}}
    events:
      moved-x: {when: "type == 'x.moved'", '...': data}
      moved-y: {when: "type == 'y.moved'", '...': data}
stocks:
  xs: {system: a, unit: things, sensor: {materialization: pa, state: new}}
  ys: {system: b, unit: things, sensor: {materialization: pb, state: new}}
flows:
  x-in: {system: a, to: xs}
  y-in: {system: b, to: ys}
blocks:
  feed-x: {type: program, system: a, run: echo 1, every: 1m, out: flow.x-in}
  feed-y: {type: program, system: b, run: echo 1, every: 1m, out: flow.y-in}
"""
SHARED = 37


def _overlap_counts(w, got):
    rows = _ok(got).get("rows") or []
    cols = [c.get("name") if isinstance(c, dict) else c for c in got.get("columns") or []]
    sign, shared = cols.index("sign"), cols.index("shared")
    ev = [r for r in rows if "event" in str(r[sign])]
    assert ev and ev[0][shared] == SHARED, rows


@pytest.fixture(scope="module")
def twins(tmp_path_factory):
    from ergostat import model as mdl
    from ergostat.store import Project
    from ergostat.web.server import Live
    from .conftest import session_home
    d = tmp_path_factory.mktemp("algebra-twins") / "twins"
    d.mkdir()
    (d / "ergostat.yaml").write_text(TWINS)
    with session_home(tmp_path_factory):
        p = Project(mdl.load(d))
    now = time.time()
    for i in range(SHARED):
        p.events.add("x.moved", item=f"x/{i % 9}", source="feed-x", data={"state": "new"}, at=now - 3000 + i)
    for i in range(23):
        p.events.add("y.moved", item=f"y/{i % 5}", source="feed-y", data={"state": "new"}, at=now - 2000 + i)
    for i, block in enumerate(("feed-x", "gone")):      # (gone: a block the model no longer has, its run kept)
        p.events.add("agent.ran", item=block, source="ergostat", at=now - 600 + 60 * i, data={
            "seconds": 3.0, "exit": 0, "ai": {"cost_usd": 0.05, "cost": "reported", "tokens": {"total": 10}}})
    return World("twins", p, Live(p), now, now - 3600, now + 5, {"system": ""})


def _params():
    out = []
    for c in CASES:
        marks = [pytest.mark.xfail(reason=f"new in the model algebra ({c.section})", strict=True)] \
            if c.new and is_current() else []
        if not is_current() and c.name in known.ALGEBRA_NEW:
            marks = [pytest.mark.xfail(reason=known.ALGEBRA_NEW[c.name], strict=True)]
        out.append(pytest.param(c, id=c.name, marks=marks))
    return out


def references(c: Case) -> list[str]:
    """The reference queries a case's check asks (the strings its closure holds that start a query)."""
    out = []
    for cell in c.check.__closure__ or ():
        v = cell.cell_contents
        for x in (v if isinstance(v, tuple) else (v,)):
            if isinstance(x, str) and x.startswith(("all", "$system", "chirp", "tasks", "modelling", "(")):
                out.append(x)
    return out


@pytest.mark.parametrize("case", [pytest.param(c, id=c.name) for c in CASES if references(c)])
def test_its_references_answer_today(case, story1):
    """A case's reference is in words both languages keep, so today's engine answers it (else a case would xfail for
    the wrong reason)."""
    for r in references(case):
        try:
            if spelling.downgrade(r) != r:
                continue                             # (a reference in new words: a case of its own checks it)
        except spelling.Unsupported:
            continue
        got = ask(story1, r)
        assert not isinstance(got, (Refused, Unsupported)), f"{r}: {getattr(got, 'reason', got)}"


@pytest.mark.parametrize("case", _params())
def test_a_new_construct(case, request):
    w = request.getfixturevalue(case.world if case.world != "story1" else "story1")
    a, b = iso(w.now - 600), iso(w.now - 120)
    text = case.query.replace("{a}", a).replace("{b}", b)
    case.check(w, ask(w, text))


def test_a_system_view_and_blocks_in_it_agree_or_say_why(story1):
    """7.6, the one question the words raise: ``$system | blocks`` and ``all | blocks in $system`` should be the same
    set before the 16 saved Agents-page queries are rewritten to the first. Recorded as today's engine answers it:
    they differ on Story 1 (the view also holds the implied block of a goal's loop), so the rewrite waits (7.6)."""
    view = ids(run("$system | where kind = block | as table", story1, written=True))
    scoped = ids(run("all | where kind = block and scope = $system | as table", story1, written=True))
    assert scoped <= view
    assert view - scoped == {"block.keep-tasks-running-held"}, sorted(view ^ scoped)
