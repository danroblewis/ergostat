"""The page as a constraint model (ergostat/layout/z3page.py; docs/solver/MODEL.md, THRESHOLDS.md): a small page of
real-shaped answers solved by Z3 — every panel placed without overlap, the stuck goal on the first screen, an empty
answer left out with its why-not, the empty space measured, the settings checked. Skipped without the solver extra."""

import itertools

import pytest

from ergostat.layout import z3page as Z
from tests.test_layout_takeaways import GOALS_Q, goals_answer, ids_answer, series_answer

z3 = pytest.importorskip("z3")


def page():
    sections = [
        {"key": "goals", "title": "Goals", "kind": "table", "query": GOALS_Q, "section": "candidate"},
        {"key": "items", "title": "Items", "kind": "table", "section": "items",
         "query": "all | materialization instance | items | first 20 | as table"},
        {"key": "readings", "title": "Readings", "kind": "time-chart", "section": "readings",
         "query": "$system | as series"},
        {"key": "nothing", "title": "Nothing", "kind": "table", "section": "runs", "query": "$system | runs | as table"},
    ]
    answers = {"goals": goals_answer(), "items": ids_answer(), "readings": series_answer(),
               "nothing": {"shape": "table", "columns": [{"name": "block", "type": "text"}], "rows": [], "total": 0}}
    return Z.instance(sections, answers, "wide", None, 760, 1230, "$system")


@pytest.fixture(scope="module")
def solved():
    return Z.solve(page(), Z.settings_of({"thresholds": {"solve_seconds": 60}}))


def test_the_page_is_solved_with_no_overlap_and_the_stuck_goal_first(solved):
    assert solved["ok"], solved
    ps = list(solved["placed"].values())
    for a in ps:
        assert 0 <= a["x"] and a["x"] + a["w"] <= 12
        for b in ps:
            if a is not b:
                assert (a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"] or a["y"] + a["h"] <= b["y"]
                        or b["y"] + b["h"] <= a["y"]), (a, b)
    assert solved["top_takeaway"] and solved["top_takeaway"] in solved["conveyed_first"]
    assert solved["placed"]["goals"]["top"]


def test_an_empty_answer_is_left_out_by_the_rules_and_said_why(solved):
    assert "nothing" not in solved["placed"]
    why = [c for c in solved["conflicts"] if c["panel"] == "nothing"]
    assert why and why[0]["what"] == "on the page"
    assert {"nothing to draw"} <= {x["id"] for x in why[0]["constraints"]}


def test_empty_space_and_data_ink_are_measured(solved):
    assert 0 < solved["fill_first"] <= 1 and 0 < solved["fill_page"] <= 1
    assert solved["data_ink_page"] is None or 0 < solved["data_ink_page"] <= 1
    prof = solved["profile"]
    assert prof["checks"] and "grounding" in prof and prof["total"] > 0


def test_the_same_facts_have_the_same_hash():
    assert page()["hash"] == page()["hash"]


def test_settings_are_checked_and_applied():
    assert Z.check_setting({"thresholds": {"data_ink": 40}, "families": {"shelves": True}}) == []
    bad = Z.check_setting({"thresholds": {"nope": 1}, "families": {"legible": "yes"}, "x": 1})
    assert len(bad) == 3
    s = Z.settings_of({"thresholds": {"data_ink": 40}, "families": {"eyes: looks": True}})
    assert s["thresholds"]["data_ink"] == 40 and s["families"]["eyes: looks"] is True
    assert s["thresholds"]["fill_first"] == Z.THRESHOLDS["fill_first"]


def test_the_page_review_runs_on_every_solve_and_flags_an_internal_materialization():
    from ergostat.layout.review import review
    inst = page()
    for c in inst["candidates"]:
        if c["group"] == "items":
            c["internal"] = True               # (as layout_solve marks ergostat's own materialization, put on the page)
    res = {"placed": {"items": {"candidate": "items", "form": "whole"}}, "conveyed_first": [], "conflicts": []}
    found = review(inst, res, Z.settings_of(None), {"stuck": ["changes-through"]})
    assert {f["check"] for f in found} >= {"a", "b", "d"}, found


def test_a_solved_page_carries_its_review(solved):
    assert isinstance(solved["review"], list)


def test_the_split_solve_and_the_one_formula_agree_on_a_small_page():
    """Logic-based Benders (content in Z3, places by the packer, failures back as no-goods) against the one formula:
    both place every section without overlap and put the stuck goal on the first screen."""
    for how in ("benders", "monolithic"):
        r = Z.solve(page(), Z.settings_of({"solve": how, "thresholds": {"solve_seconds": 60}}))
        assert r["ok"], (how, r.get("why"))
        assert r["top_takeaway"] in r["conveyed_first"], how
        ps = list(r["placed"].values())
        for a in ps:
            for b in ps:
                if a is not b:
                    assert (a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"] or a["y"] + a["h"] <= b["y"]
                            or b["y"] + b["h"] <= a["y"]), (how, a, b)


def test_the_packer_grows_a_panel_within_its_range_into_the_hole_beside_a_taller_one_and_measures_holes():
    """The owner (2026-12-07): a short panel beside a good one leaves white space. A first-screen panel is grown
    within its height range (``grow``) into the space under it; the holes are what no first-screen panel covers."""
    tall = {"g": "a", "w": 8, "h": 400, "grow": 400, "top": True, "imp": 2}
    short = {"g": "b", "w": 4, "h": 100, "grow": 380, "top": True, "imp": 1}
    rest = {"g": "c", "w": 12, "h": 300, "grow": 300, "top": False, "imp": 0}
    got = Z._skyline([tall, short, rest], 700, 16)
    assert got["grown"]["b"] == 380 and got["H1"] == 700
    # (the hole under b: 4 columns x (400 + 16 - 380 - 16) px; under both, down to the fold: 12 x (700 - 416))
    assert got["holes"] == 4 * 20 + 12 * (700 - 416)
    fixed = Z._skyline([tall, {**short, "grow": 100}, rest], 700, 16)
    assert fixed["holes"] > got["holes"] and fixed["share"] > got["share"]
    assert got["pos"]["c"][1] == 416                        # (the rest under the grown first screen)


def test_no_holes_is_an_aspiration_loosened_a_step_at_a_time():
    M = Z.Model(page(), Z.settings_of(None))
    assert M.hole_levels == [5, 10, 15, 20, 25] and M.holes_at == 5
    base = M.active()
    assert "holes<=5" in {str(b) for b in base}
    nb = M.loosen_holes(["holes<=5"], base)
    assert M.holes_at == 10 and "holes<=10" in {str(b) for b in nb} and "holes<=5" not in {str(b) for b in nb}
    assert M.loosen_holes(["dense"], nb) is None


def test_a_solved_page_says_its_holes_and_each_panel_its_height(solved):
    assert "share" in solved["holes"] and solved["holes"]["level"] in (5, 10, 15, 20, 25)
    for q in solved["placed"].values():
        assert q["height"] == "fit" or q["height"] in ("box", "tall") or q["height"] == q["h"]
        assert q["grows_to"] >= q["h"] - q["grew"]



def _every_placement(items, F, gap):
    """Exhaustive: any order, any columns, each on the skyline under it (no pruning): whether a first screen fits."""
    its = [(i["w"], i["h"] + gap) for i in items]

    def go(sky, left):
        if not left:
            return True
        for k, (w, h) in enumerate(left):
            for x in range(13 - w):
                y = max(sky[x:x + w])
                if y + h <= F + gap and go(sky[:x] + (y + h,) * w + sky[x + w:], left[:k] + left[k + 1:]):
                    return True
        return False
    return go((0,) * 12, tuple(its))


def _first_screens(n, seed):
    import random
    rnd = random.Random(seed)
    for _ in range(n):
        yield [{"g": str(j), "w": rnd.choice([3, 4, 6, 8, 9, 12]), "h": rnd.randint(40, 500), "top": True, "imp": 0}
               for j in range(rnd.randint(2, 5))]


def test_the_exact_placement_search_agrees_with_every_placement_and_its_places_do_not_overlap():
    """``placeable`` (the no-goods' proof): False only where no order and no columns place the first screen; where it
    places one, its places are on the screen and apart."""
    for items in _first_screens(300, 7):
        got = Z.placeable(items, 700, 16)
        assert got is _every_placement(items, 700, 16), items
        if got:
            ok, pos = Z.placeable(items, 700, 16, placement=True)
            boxes = [(pos[i["g"]][0], pos[i["g"]][1], i["w"], i["h"] + 16) for i in items]
            assert all(x + w <= 12 and y + h <= 716 for x, y, w, h in boxes)
            for a, b in itertools.combinations(boxes, 2):
                assert a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0] or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1]


def test_the_packing_bounds_hold_of_every_first_screen_that_can_be_placed():
    """The master's packing-aware relaxation cuts off no placeable page: each row weighting and each stack holds of
    every first screen some placement places (so of every one the packer places)."""
    from fractions import Fraction
    ws, st = Z.row_weights((3, 4, 6, 8, 9, 12)), Z.stacks([3, 4, 6, 8, 9, 12])
    assert any(u == {w: Fraction(w, 12) for w in (3, 4, 6, 8, 9, 12)} or all(u.get(w, 0) >= Fraction(w, 12)
               for w in (3, 4, 6, 8, 9, 12)) for u in ws)          # (the area, or one stronger than it)
    assert any(u.get(8) == 1 and u.get(9) == 1 and u.get(12) == 1 for u in ws)     # (the widest row)
    for items in _first_screens(300, 11):
        if not _every_placement(items, 700, 16):
            continue
        its = [(i["w"], i["h"] + 16) for i in items]
        for u in ws:
            assert sum(u.get(w, 0) * h for w, h in its) <= 716, (u, items)
        for K, E in st:
            assert sum(h for w, h in its if w in K) + max((h for w, h in its if w in E), default=0) <= 716


def test_a_first_screen_proved_unplaceable_stays_so_with_more_panels_or_any_wider_or_taller():
    """The generalising no-good's premise: what no placement places, none places with a panel more, or one of them
    wider or taller."""
    import random
    rnd = random.Random(3)
    for items in _first_screens(300, 5):
        if Z.placeable(items, 700, 16) is not False:
            continue
        more = [dict(i) for i in items]
        k = rnd.randrange(len(more))
        more[k]["w"] = rnd.choice([w for w in (3, 4, 6, 8, 9, 12) if w >= more[k]["w"]])
        more[k]["h"] += rnd.randint(0, 100)
        if len(more) < 5:
            more.append({"g": "x", "w": rnd.choice([3, 4, 6]), "h": rnd.randint(40, 200), "top": True, "imp": 0})
        assert not _every_placement(more, 700, 16), (items, more)


def test_the_packer_places_a_first_screen_its_orders_miss_when_a_placement_exists():
    """The three orders are a heuristic; when none places a first screen the exact search's placement is used, so
    what the packer fails to place is only what nothing can place."""
    for items in _first_screens(300, 13):
        for i in items:
            i["grow"] = i["h"]
        assert (Z._skyline(items, 700, 16) is not None) is _every_placement(items, 700, 16), items


def test_a_lifted_no_good_rules_out_exactly_the_first_screens_holding_a_larger_copy_of_the_unplaceable_set():
    """A proved no-good is by sizes: Hall's counts over the set's antichains hold exactly when the first screen has,
    for each of its panels, a panel of its own at least as wide and as tall."""
    import random
    rnd = random.Random(1)
    ge = lambda a, b: a[0] >= b[0] and a[1] >= b[1]                         # noqa: E731
    for _ in range(1500):
        T = [(rnd.choice([3, 4, 6]), rnd.choice([1, 2, 3])) for _ in range(rnd.randint(1, 4))]
        P = [(rnd.choice([3, 4, 6]), rnd.choice([1, 2, 3])) for _ in range(rnd.randint(1, 5))]
        matched = any(all(ge(P[k], t) for k, t in zip(perm, T)) for perm in itertools.permutations(range(len(P)), len(T)))
        counts = all(sum(1 for p in P if any(ge(p, a) for a in A)) >= need for A, need in Z._hall(T))
        assert matched is counts, (T, P)


def test_the_engine_faults_are_never_marked_internal_as_upkeep_is():
    """ergostat's own materializations are its upkeep, out of the page's reach; its open faults are a part of its work not
    being done, counted in the header: in reach, by their materialization or by their rows' ids."""
    from types import SimpleNamespace
    from ergostat.web.layout_solve import mark_internal
    secs = [{"key": "items:ergostat.question", "query": "q1", "materialization": "ergostat.question"},
            {"key": "items:ergostat.fault", "query": "q2", "materialization": "ergostat.fault"},
            {"key": "x", "query": "q"}]
    ans = {"x": {"columns": ["id", "state"], "rows": [["ergostat.fault/evaluating", "open"]]}}
    mark_internal(SimpleNamespace(items={}), secs, ans)
    assert [s.get("internal") for s in secs] == [True, False, None]


def test_a_blocks_runs_and_episodes_are_its_doing_not_upkeep():
    """ergostat keeps a block's runs and episodes as its own items (ergostat.run/..., ergostat.episode/...), but each
    row names the block it is about: that part's doing, in reach as the part is; rows of its own items that name no
    part (its decisions, its questions) stay its upkeep."""
    from types import SimpleNamespace
    from ergostat.web.layout_solve import mark_internal
    secs = [{"key": "e", "query": "$system | episodes | as table"}, {"key": "d", "query": "$system | inbox | as table"},
            {"key": "c", "query": "$system | episodes | count by time | as series"}]
    ans = {"e": {"columns": ["id", "block", "kind"], "rows": [["ergostat.episode/lb-feed/1", "lb-feed", "started"]]},
           "d": {"columns": ["id", "state"], "rows": [["ergostat.inbox/request/1", "open"]]}}
    mark_internal(SimpleNamespace(items={}), secs, ans)
    assert [s.get("internal") for s in secs] == [None, True, None]


def test_every_component_of_a_section_can_be_chosen_not_only_its_own():
    """A section's answer is offered in each component that draws it (``KEY~component``); the section's variables are
    its own, so choosing another component than the one its configuration names is a choice the model can make (they
    shared the own candidate's names, and no ``KEY~...`` was ever drawn: a table's scatter, a series' table)."""
    inst = page()
    M = Z.Model(inst, Z.settings_of(None))
    others = [p["id"] for p in M.P if "~" in p["id"]]
    assert others, [p["id"] for p in M.P]
    for pid in others:
        assert M.check([M.V[pid]["included"]], 30) == z3.sat, pid


def test_a_rendering_dominated_by_another_component_of_its_section_is_left_out():
    """A section's components (its own and KEY~xy, KEY~table ...) may draw the same propositions: one no better under
    any rule than another's (or the same in every constant the model reads) is left out, as within one component. Each
    one left out has a rendering kept in another component of its section that conveys the same propositions at the same
    span, no taller, and it is never the section's own component's when the other is not its own."""
    rows = [["router-budget", "model", 13], ["router-spend", "dynamics", 3], ["router-budget", "control", 10],
            ["router-budget", "loop", 7], ["routed-ticket", "process", 2], ["routed-ticket", "lifecycle", 2]]
    inst = Z.instance([{"key": "scopes", "title": "scopes", "kind": "table", "section": "generated",
                        "query": "$system | scopes | as table"}],
                      {"scopes": {"shape": "table", "rows": rows, "total": len(rows), "columns": [
                          {"name": "name", "type": "text"}, {"name": "view", "type": "text", "role": "dim"},
                          {"name": "elements", "type": "number", "role": "measure"}]}},
                      "wide", None, 760, 1230, "$system")
    Z.CROSS_DOMINANCE = False
    try:
        before = Z.Model(inst, Z.settings_of(None))
    finally:
        Z.CROSS_DOMINANCE = True
    after = Z.Model(inst, Z.settings_of(None))
    keys = lambda p, o: frozenset(next(t.get("key") or t["id"] for t in p["takeaways"] if t["id"] == x)   # noqa: E731
                                  for x in o["conveys"])
    kept = {(p["group"], p["id"], o["rid"], o["w"]) for p in after.P for o in p["options"]}
    for p in before.P:
        for o in p["options"]:
            if (p["group"], p["id"], o["rid"], o["w"]) in kept:
                continue
            assert any(q["id"] != p["id"] and (q["own"] or not p["own"]) and keys(q, a) == keys(p, o)
                       and a["w"] == o["w"] and a["h"] <= o["h"]
                       for q in after.P if q["group"] == p["group"] for a in q["options"]), (p["id"], o["rid"], o["w"])
    # (the same page's propositions: every one a section could convey it still can)
    assert after.dominated_across and len(kept) < sum(len(p["options"]) for p in before.P)
    conv = lambda M: {(p["group"], keys(p, o)) for p in M.P for o in p["options"]}                     # noqa: E731
    assert {g for g, _ in conv(before)} == {g for g, _ in conv(after)}
    assert {k for _, ks in conv(before) for k in ks} == {k for _, ks in conv(after) for k in ks}



def test_the_preferences_page_is_never_worse_than_the_first_satisfying_one_and_no_worse_than_the_cores():
    """Preferences that cannot all hold (a layout last seen in another component than a section's own: stability
    against own component): the solution-improving search keeps the best page found, proves it the least weight given
    up here, never gives up more than the page the aspirations left, and no more than the core-guided rounds before."""
    sections = [
        {"key": "goals", "title": "Goals", "kind": "table", "query": GOALS_Q, "section": "candidate"},
        {"key": "items", "title": "Items", "kind": "table", "section": "items",
         "query": "all | materialization instance | items | first 20 | as table"},
        {"key": "readings", "title": "Readings", "kind": "time-chart", "section": "readings",
         "query": "$system | as series"},
    ]
    answers = {"goals": goals_answer(), "items": ids_answer(), "readings": series_answer()}
    inst = Z.instance(sections, answers, "wide", None, 300, 1230, "$system")
    prev = {"placed": {"readings": {"candidate": "readings~stat", "w": 4}, "goals": {"candidate": "goals", "w": 12},
                       "items": {"candidate": "items~xy", "w": 3}}}
    got = {}
    was = Z.PREFERENCES
    try:
        for how in ("cores", "improving"):
            Z.PREFERENCES = how
            r = Z.solve(inst, Z.settings_of({"thresholds": {"solve_seconds": 60}}), prev, why_not=False)
            assert r["ok"], r.get("why")
            got[how] = r["profile"]["preferences_solved"]
    finally:
        Z.PREFERENCES = was
    p = got["improving"]
    assert p["rounds"] > 1 and p.get("proved"), p          # (not all at once: the search ran, and ended proved)
    assert p["cost"] <= p["first"] and p["cost"] <= got["cores"]["cost"], got
    assert 0 < p["kept"] < p["of"], p


def test_a_waiting_solve_cuts_the_why_nots_never_the_page(solved):
    """The server solves one page at a time; a page's why-nots (explanation, after the page is given) stop while
    another page's solve waits, said so, and the page itself is the same (c32: looks waited 95-239 s behind them)."""
    given = []
    got = Z.solve(page(), Z.settings_of({"thresholds": {"solve_seconds": 60}}), on_page=given.append,
                  yields=lambda: True)
    assert got["ok"] and given and given[0]["placed"].keys() == got["placed"].keys()
    assert {k: (p["x"], p["w"]) for k, p in got["placed"].items()} == \
        {k: (p["x"], p["w"]) for k, p in solved["placed"].items()}
    # (what needs no search stays: an empty answer's why is a fact)
    assert any(c["panel"] == "nothing" and c["constraints"] for c in got["conflicts"])
    asked = [c for c in got["conflicts"] if c["panel"] != "nothing"]
    assert all(c["what"] == "not asked: another page's solve was waiting" for c in asked), asked


def test_the_placement_searches_that_decide_nothing_spend_a_budget_of_work(monkeypatch):
    """Model.placeable: nodes walked by a search that decided nothing are charged (never a proof, a placement, or a
    cached answer); once PLACE_NODES is spent each search walks PLACE_NODES_AFTER at most (c33: 23 undecided searches
    of 200,000 nodes, 193 s of a goal page's packing)."""
    import functools
    from types import SimpleNamespace
    asked, answer = [], {"r": None}

    @functools.lru_cache(maxsize=None)
    def search(its, F, gap, nodes):
        asked.append(nodes)
        return answer["r"], (), nodes if answer["r"] is None else 7
    monkeypatch.setattr(Z, "_search", search)
    M = SimpleNamespace(F=700, gap=16, place_left=Z.PLACE_NODES)
    item = lambda w: {"g": f"p{w}", "w": w, "h": 100}               # noqa: E731
    answer["r"] = False                                              # (a proof: free)
    assert Z.Model.placeable(M, [item(5)]) is False and M.place_left == Z.PLACE_NODES
    answer["r"] = None
    for w in range(1, 7):                                            # (undecided: charged, then the small bound)
        Z.Model.placeable(M, [item(w), item(12)])
    assert M.place_left <= 0 and asked[-1] == Z.PLACE_NODES_AFTER
    left = M.place_left
    Z.Model.placeable(M, [item(6), item(12)])                        # (asked before, at that bound: cached, free)
    assert M.place_left == left


def test_the_plans_order_never_decides_the_page():
    """The candidates are declared to the solver by what they are worth (the most important takeaway each holds, then
    data ink, then id), never in the plan's order: the same answers listed in any order solve to the same page."""
    sections = [
        {"key": "goals", "title": "Goals", "kind": "table", "query": GOALS_Q, "section": "candidate"},
        {"key": "items", "title": "Items", "kind": "table", "section": "items",
         "query": "all | materialization instance | items | first 20 | as table"},
        {"key": "readings", "title": "Readings", "kind": "time-chart", "section": "readings",
         "query": "$system | as series"},
    ]
    answers = {"goals": goals_answer(), "items": ids_answer(), "readings": series_answer()}
    pages, declared = [], []
    for order in itertools.permutations(sections):
        inst = Z.instance(list(order), answers, "wide", None, 760, 1230, "$system")
        declared.append([c["id"] for c in inst["candidates"]])
        r = Z.solve(inst, Z.settings_of({"thresholds": {"solve_seconds": 60}}), why_not=False)
        pages.append({g: (p["candidate"], p["rid"], p["x"], p["y"], p["w"]) for g, p in r["placed"].items()})
    assert all(d == declared[0] for d in declared) and all(p == pages[0] for p in pages)


def test_a_column_of_one_value_is_said_once_in_the_caption_and_not_drawn():
    """A table of ten blocks whose kind is "block" in every row and whose system is empty in every row draws neither
    column: its placement names them as said once, which the page writes in its caption ("every row: kind block, no
    system"), and its height counts that caption line."""
    rows = [[f"block.f{i}", "block", f"f{i}", None] for i in range(10)]
    answer = {"shape": "table", "rows": rows, "columns": [{"name": "id"}, {"name": "kind"}, {"name": "name"},
                                                           {"name": "system"}]}
    inst = Z.instance([{"key": "parts", "title": "parts", "kind": "table", "section": "parts",
                        "query": "$system | blocks program"}], {"parts": answer}, "wide", None, 760, 1230, "$system",
                      chrome=20)
    opts = [o for c in inst["candidates"] if c["component"] == "table" for o in c["options"]]
    assert opts and all(set(str(o["options"].get("columns") or "").removeprefix("-").split("+")) >= {"kind", "system"}
                        for o in opts)
    r = Z.solve(inst, Z.settings_of({"thresholds": {"solve_seconds": 60}}), why_not=False)
    assert r["placed"]["parts"]["once"] == [["kind", "block"], ["system", None]]
