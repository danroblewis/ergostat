"""The model query's control drawings (docs/QUERYING.md *Narrowing and widening*; docs/proposals/control-queries.md):
``all | as control`` is every loop of the model, ``goal X`` that goal's loop alone (drawn as its row when the panel says
no layout), a narrowing step never grows the answer, and ``loops`` is the one step that widens to the loops through what
is selected. Table-driven: a query, the loops it draws, the rows it answers, and the layout it asks for."""

from __future__ import annotations

import time

import pytest

from ergostat import model as mdl
from ergostat.store import Project
from ergostat.web.server import Live
from tests.test_model_query import NOW, ask, chirp  # noqa: F401  (the fixture)

# shop: a system with a subsystem, two goals in it on one stock (their loops share the stock), one goal outside
SHOP = """\
name: shop
systems:
  shop: {description: the shop}
  web: {within: shop, description: the web tier}
stocks:
  queue: {system: shop, unit: orders}
  shipped: {system: shop, unit: orders}
  pods: {system: web, unit: pods}
flows:
  arrive: {system: shop, to: queue}
  ship: {system: shop, from: queue, to: shipped}
  scale-up: {system: web, to: pods}
  scale-down: {system: web, from: pods}
goals:
  queue-short: {system: shop, stock: queue, hold: "<= 10"}
  pods-enough: {system: web, stock: pods, hold: ">= 3"}
  pods-few: {system: web, stock: pods, hold: "<= 20"}
blocks:
  shipper: {type: program, system: shop, goal: queue-short, run: echo 1, out: flow.ship}
  scaler: {type: program, system: web, goal: pods-enough, run: echo 1, out: flow.scale-up}
  trimmer: {type: program, system: web, goal: pods-few, run: echo 1, out: flow.scale-down}
"""


@pytest.fixture(scope="module")
def shop(tmp_path_factory):
    d = tmp_path_factory.mktemp("mqc") / "shop"
    d.mkdir()
    (d / "ergostat.yaml").write_text(SHOP)
    p = Project(mdl.load(d))
    return p, Live(p)


@pytest.fixture(scope="module")
def models(chirp, shop):  # noqa: F811
    """Both, made before any test's own home is named (a fixture asked for by name inside a test would be made after)."""
    return {"chirp": chirp, "shop": shop}


def asked(pl, text, values=None):
    p, live = pl
    from ergostat.modelquery.answer import answer
    return answer(live, p, text, {"system": ""} if values is None else values, NOW - 3600, NOW, 60,
                  time.monotonic() + 10)


def drawn(got) -> set[str]:
    """The nodes a control drawing draws, not its ports (a wire to a part left out ends at one)."""
    return {n["id"] for n in got["nodes"] if not n["id"].startswith("term:")}


def sums(got) -> set[str]:
    """The loops drawn: one summing junction (comparator) a goal's loop."""
    return {n["id"][4:] for n in got["nodes"] if n["id"].startswith("sum:")}


MODELLING = {"requests-handled", "events-explained", "model-fits"}
EVERY = {"pending-short", *MODELLING}

# (fixture, query, the loops drawn, the rows' goals in order, the layout the answer asks for)
CASES = [
    ("chirp", "(all; ergostat) | as control", EVERY, ["pending-short", "requests-handled", "events-explained", "model-fits"],
     None),
    ("chirp", "all | as control", {"pending-short"}, ["pending-short"], None),   # (ergostat's own left out: 2026-12-16)
    ("chirp", "ergostat | as control", MODELLING, ["requests-handled", "events-explained", "model-fits"], None),
    ("chirp", "$system | as control", {"pending-short"}, ["pending-short"], None),
    ("chirp", "chirp | as control", {"pending-short"}, ["pending-short"], None),
    ("chirp", "modelling | as control", MODELLING, ["requests-handled", "events-explained", "model-fits"], None),
    ("chirp", "all | drop where internal | as control", {"pending-short"}, ["pending-short"], None),
    ("chirp", "(all; ergostat) | where internal | as control", MODELLING, ["requests-handled", "events-explained", "model-fits"],
     None),
    ("chirp", "all | goal pending-short | as control", {"pending-short"}, ["pending-short"], "row"),
    ("chirp", "$system | goal pending-short | as control", {"pending-short"}, ["pending-short"], "row"),
    ("chirp", "(all; ergostat) | goal model-fits | as control", {"model-fits"}, ["model-fits"], "row"),
    ("chirp", "(all; ergostat) | goal events-explained | as control", {"events-explained"}, ["events-explained"], "row"),
    ("chirp", "(all; ergostat) | goal model-fits | goal events-explained | as control", set(), [], None),
    ("chirp", "(all; ergostat) | goal model-fits | drop where internal | as control", set(), [], None),
    ("chirp", "all | keep stock.tasks-pending | as control", set(), [], None),
    ("chirp", "all | goal pending-short | keep stock.tasks-pending | as control", set(), [], None),
    ("chirp", "all | where kind = goal and system = chirp | as control", {"pending-short"}, ["pending-short"], None),
    ("chirp", "all | keep stock.tasks-pending | loops | as control", {"pending-short"}, ["pending-short"], None),
    ("chirp", "(all; ergostat) | goal model-fits | loops | as control", MODELLING, ["model-fits", "requests-handled",
                                                                         "events-explained"], None),
    ("chirp", "(all; ergostat) | keep block.judge | loops | as control", MODELLING,
     ["requests-handled", "events-explained", "model-fits"], None),
    ("shop", "all | as control", {"queue-short", "pods-enough", "pods-few"}, ["queue-short", "pods-enough", "pods-few"],
     None),
    ("shop", "$system | as control", {"queue-short"}, ["queue-short"], None),
    ("shop", "web | as control", {"pods-enough", "pods-few"}, ["pods-enough", "pods-few"], None),
    ("shop", "all | goal pods-enough | as control", {"pods-enough"}, ["pods-enough"], "row"),
    ("shop", "web | goal pods-enough | as control", {"pods-enough"}, ["pods-enough"], "row"),
    ("shop", "shop | goal pods-enough | as control", set(), [], None),        # (inside web: not in shop's own view)
    ("shop", "all | where kind = goal and system = web | as control", {"pods-enough", "pods-few"},
     ["pods-enough", "pods-few"], None),
    ("shop", "all | keep stock.pods | loops | as control", {"pods-enough", "pods-few"}, ["pods-enough", "pods-few"],
     None),
    ("shop", "all | goal pods-enough | loops | as control", {"pods-enough", "pods-few"}, ["pods-enough", "pods-few"],
     None),
    ("shop", "all | goal queue-short | loops | as control", {"queue-short"}, ["queue-short"], None),
]


@pytest.mark.parametrize("which, text, loops, rows, layout", CASES, ids=[c[1] for c in CASES])
def test_a_control_query_draws_these_loops(models, which, text, loops, rows, layout):
    got = asked(models[which], text)
    assert sums(got) == loops
    assert loops <= set(got["loops"])          # (a whole drawing's loops say each goal's state, a box's too)
    if " | " in text.split(" | as ")[0]:            # (narrowed: the loops it selected, and no other)
        assert set(got["loops"]) == loops
    assert [r["goal"] for r in got["rows"]] == rows
    assert got.get("layout") == layout


def test_all_as_control_opens_every_system(chirp):  # noqa: F811
    got = asked(chirp, "all | as control")
    assert not any(n.get("role") == "subsystem" for n in got["nodes"])           # modelling's loops, not its box
    assert drawn(got) == drawn(asked(chirp, "all | open all | as control"))
    top = asked(chirp, "$system | as control")["nodes"]           # (the top's view: modelling, ergostat's own, not there)
    assert not any(n.get("role") == "subsystem" and "modelling" in n["id"] for n in top)
    assert any(n.get("role") == "subsystem" for n in asked(chirp, "(all; ergostat) | fold modelling | as control")["nodes"])


def test_keep_stock_loops_is_every_loop_through_it_and_nothing_else(shop):
    got = asked(shop, "all | keep stock.pods | loops | as table")
    every = {g for g in ("queue-short", "pods-enough", "pods-few")
             if "stock.pods" in {r[0] for r in asked(shop, f"all | goal {g} | as table")["rows"]}}
    assert every == {"pods-enough", "pods-few"}
    widened = asked(shop, "all | keep stock.pods | loops | goal pods-few | as table")       # (a select step after it)
    assert "goal.pods-few" in {r[0] for r in widened["rows"]}
    drawn_ = asked(shop, "all | keep stock.pods | loops | as control")
    assert sums(drawn_) == every and "sum:queue-short" not in drawn(drawn_)
    assert got["rows"] and "loop" in [c["name"] for c in got["columns"]]          # (before as table: its rows, as ever)


# ---- monotonicity: a narrowing step never grows the answer
BASES = {"chirp": ["all", "$system", "chirp", "modelling", "all | goal pending-short", "(all; ergostat) | goal model-fits",
                   "all | keep stock.tasks-pending | loops"],
         "shop": ["all", "$system", "web", "all | goal pods-enough", "all | keep stock.pods | loops"]}
NARROW = {"chirp": ["goal pending-short", "goal model-fits", "keep stock.tasks-pending", "drop where internal",
                    "drop where kind = flow", "where kind = goal", "where system = chirp", "where internal",
                    "around stock.tasks-pending within 1", "materialization task", "goal events-explained"],
          "shop": ["goal pods-enough", "goal pods-few", "keep stock.pods", "drop where kind = flow",
                   "where kind = goal", "where system = web", "around stock.pods within 1"]}


def _ok(pl, text):
    from ergostat.modelquery import QueryError
    try:
        return asked(pl, text)
    except QueryError:
        return None                       # (a step the parts before do not allow: keep X not among them)


@pytest.mark.parametrize("which", ["chirp", "shop"])
@pytest.mark.parametrize("view", ["control", "dynamics", "table"])
def test_a_narrowing_step_never_grows_the_answer(models, which, view):
    pl = models[which]
    checked = 0
    for base in BASES[which]:
        if view == "table" and base.endswith("| loops"):     # (before as table, loops lists the loops: rows, not parts)
            continue
        before = asked(pl, f"{base} | as {view}")
        for step in NARROW[which]:
            after = _ok(pl, f"{base} | {step} | as {view}")
            if after is None:
                continue
            checked += 1
            said = f"{base} | {step} | as {view}"
            assert after["parts"] <= before["parts"], said
            if view == "table":
                assert {r[0] for r in after["rows"]} <= {r[0] for r in before["rows"]}, said
            elif view == "control":
                assert sums(after) <= sums(before) or not sums(before) and not sums(after), said
                assert {r["goal"] for r in after["rows"]} <= {r["goal"] for r in before["rows"]}, said
                if not any(n.get("role") == "subsystem" for n in before["nodes"]):   # (a box holds what it folds)
                    assert drawn(after) <= drawn(before), said
    assert checked >= 20


# desk: a loop at the top level and one closed system beside it (no other system to be a row with)
DESK = """\
name: desk
systems:
  tickets: {description: the tickets}
stocks:
  spend: {unit: USD}
  open: {system: tickets, unit: tickets}
flows:
  charge: {to: spend}
  arrive: {system: tickets, to: open}
goals:
  budget: {stock: spend, hold: "<= 1"}
  held: {system: tickets, stock: open, hold: "<= 40"}
blocks:
  gate: {type: program, goal: budget, run: echo 1, out: flow.charge}
"""


def test_one_closed_system_beside_other_parts_is_drawn_with_its_r_and_y(tmp_path):
    """A closed system that no wire joins, drawn beside the top's own loop, says its goals' r in and y out (it was a box
    with no wire, "0×3", when `drop internal` left it alone); its p×m is as drawn."""
    d = tmp_path / "desk"
    d.mkdir()
    (d / "ergostat.yaml").write_text(DESK)
    p = Project(mdl.load(d))
    got = asked((p, Live(p)), "$system | as control")
    ids = {n["id"]: n for n in got["nodes"]}
    assert "sys:tickets" in ids and "ref:top:tickets" in ids and "out:top:tickets" in ids
    assert (ids["sys:tickets"].get("fn") or {}).get("expr") == "1×1"
