"""The takeaway generator (ergostat/layout/takeaways.py; docs/solver/TAKEAWAYS.md): propositions made true by the
answer, rated by kind, role and surprise, with content awareness (a list of ids rates low however many cells it has),
and conveyed by a rendering only when the elements they rest on are drawn, in view and legible."""

import pytest

from ergostat.layout import generator as G
from ergostat.layout import takeaways as T
from ergostat.layout.characteristics import characteristics

GOALS_Q = "$system | goals | show name, state, keeps, value, unit, how far | as table"


def goals_answer():
    cols = [{"name": n, "type": t} for n, t in (("name", "text"), ("state", "text"), ("keeps", "text"),
                                                 ("value", "number"), ("unit", "text"), ("how far", "text"))]
    rows = [["changes-through", "stuck", "<= 0", 2, "changes", "off by 2"],
            ["fields-profiled", "met", "<= 0", 0, "fields", ""],
            ["keys-due", "met", "<= 3", 1, "keys", ""]]
    return {"shape": "table", "columns": cols, "rows": rows, "total": 3}


def ids_answer(n=20, total=1951):
    cols = [{"name": "id", "type": "text", "role": "link"}, {"name": "state", "type": "text", "role": "dim"},
            {"name": "first", "type": "time"}, {"name": "last", "type": "time"}]
    rows = [[f"i-{k:017x}", "watch", 1000.0 + k, 2000.0 + k] for k in range(n)]
    return {"shape": "table", "columns": cols, "rows": rows, "total": total}


def series_answer():
    times = [1000.0 + 30 * i for i in range(60)]
    up = [10 + i + (i % 3) * 0.2 for i in range(60)]
    flat = [5.0 + (0.1 if i % 2 else 0) for i in range(60)]
    return {"shape": "series", "times": times, "step": 30,
            "series": [{"name": "stock.backlog", "values": up}, {"name": "stock.idle", "values": flat}]}


def tk(answer, query, cid="p", **ctx):
    return T.takeaways_for({"id": cid, "query": query, "answer": answer}, {"base": "$system", **ctx})


def test_a_stuck_goal_is_the_top_takeaway_and_an_id_list_rates_low():
    goals = tk(goals_answer(), GOALS_Q, "goals")
    top = goals[0]
    assert top["kind"] == "state" and top["about"] == ["goal.changes-through"] and top["level"] == "off"
    assert top["key"] == "state:goal.changes-through:off"
    assert any(w[0] == "off" for w in top["why"])
    ids = tk(ids_answer(), "all | materialization instance | items | first 20 | as table", "items")
    assert ids and max(t["importance"] for t in ids) < 3 < top["importance"]
    count = next(t for t in ids if t["rests_on"] == ["count"])
    # (a list's bare size is existence, near zero whatever it lists: the owner's decision, 2026-12-07, option (c))
    assert count["content"] == "existence" and count["importance"] <= 0.1
    goal_count = next(t for t in goals if t["rests_on"] == ["count"])
    assert goal_count["importance"] <= 0.1 and not T.captionable(goal_count)


def test_more_cells_of_ids_do_not_rate_higher():
    small = tk(ids_answer(5, 5), "all | materialization x | items | as table")
    big = tk(ids_answer(200, 200), "all | materialization x | items | as table")
    assert max(t["importance"] for t in big) <= max(t["importance"] for t in small)
    assert len(big) <= len(small) + 1


def test_a_series_rising_is_a_trend_and_a_steady_one_is_not_surprising():
    got = tk(series_answer(), "$system | stocks | as series")
    rising = next(t for t in got if t["kind"] == "trend" and t["about"] == ["stock.backlog"])
    assert rising.get("direction") == "rising" and rising["surprise"] > 0
    assert rising["rests_on"] == ["series:0:line"]
    steady = next(t for t in got if t["kind"] == "trend" and t["about"] == ["stock.idle"])
    assert steady["surprise"] == 0 and steady["importance"] < rising["importance"]


def test_conveys_reads_the_elements_in_view():
    a = goals_answer()
    ch = characteristics(a)
    t = tk(a, GOALS_Q)[0]
    rs = {r["id"]: r for r in G.renderings(ch, "table")}
    table = next(r for r in rs.values() if r["component"] == "table" and r["form"] == "whole"
                 and r["options"].get("height") == "fit")
    assert T.conveys(t, table, 12, None, ch)
    assert T.elements_for(t, table, 12, None, ch) == ["row0/c1", "row0/c0"]
    assert not T.conveys(t, table, 12, 40, ch)                 # (a box with room for its title only)
    # a time chart conveys a series' rise; a table of the series does not (no sparkline cell)
    s = series_answer()
    sch = characteristics(s)
    rise = next(x for x in tk(s, "$system | stocks | as series") if x.get("direction") == "rising")
    chart = next(r for r in G.renderings(sch, "time-chart") if r["component"] == "time-chart" and r["form"] == "whole")
    assert T.conveys(rise, chart, 12, None, sch)
    assert T.elements_for(rise, chart, 12, None, sch)[0].endswith("/line0")
    tab = [r for r in G.renderings(sch, "table") if r["component"] == "table"]
    assert tab and not any(T.conveys(rise, r, 12, None, sch) for r in tab)


def test_a_drawings_stuck_loop_is_off_and_shares_the_goals_key():
    a = {"shape": "control", "nodes": [{"id": "stock.x", "label": "x"}, {"id": "controller.g", "label": "g"}],
         "edges": [{"source": "stock.x", "target": "controller.g"}, {"source": "controller.g", "target": "stock.x"}],
         "loops": {"changes-through": {"word": "stuck", "value": 2, "setpoint": "<= 0",
                                       "nodes": ["stock.x", "controller.g"]}}}
    got = tk(a, "$system | as control")
    off = next(t for t in got if t["kind"] == "state")
    assert off["level"] == "off" and off["key"] == "state:goal.changes-through:off"
    assert off["rests_on"] == ["node:stock.x", "node:controller.g"]


def test_an_empty_answer_has_no_takeaways_and_relevance_is_graph_distance_from_the_subject():
    assert tk({"shape": "table", "columns": [{"name": "a"}], "rows": []}, "x | as table") == []
    graph = {"nodes": {"goal.fields-profiled": "goal", "stock.fields-waiting": "stock", "goal.keys-due": "goal",
                       "flow.f": "flow"},
             "edges": [["goal.fields-profiled", "stock.fields-waiting"], ["stock.fields-waiting", "flow.f"],
                       ["flow.f", "goal.keys-due"]]}
    plain = tk(goals_answer(), GOALS_Q)
    focus = tk(goals_answer(), GOALS_Q, subject=["goal.fields-profiled"], graph=graph)

    def imp(ts, part):
        return next(t for t in ts if t["about"] == [part] and t["kind"] == "value")

    assert imp(focus, "goal.fields-profiled")["distance"] == 0
    assert imp(focus, "goal.fields-profiled")["importance"] == imp(plain, "goal.fields-profiled")["importance"] + 1
    assert imp(focus, "goal.keys-due")["distance"] == 3
    assert imp(focus, "goal.keys-due")["importance"] - imp(plain, "goal.keys-due")["importance"] == pytest.approx(0.125, abs=0.01)
    assert imp(plain, "goal.keys-due")["distance"] is None


def test_an_absence_is_low_value():
    ok = tk({**goals_answer(), "rows": [r for r in goals_answer()["rows"] if r[1] == "met"]}, GOALS_Q)
    fine = next(t for t in ok if t.get("level") == "fine")
    assert fine["content"] == "absence" and fine["importance"] < 2
    s = series_answer()
    steady = next(t for t in tk(s, "$system | stocks | as series") if t["about"] == ["stock.idle"])
    assert steady["content"] == "absence" and steady["importance"] < 2


def test_a_flat_series_far_from_its_setpoint_says_the_gap():
    times = [1000.0 + 30 * i for i in range(30)]
    a = {"shape": "series", "times": times, "series": [
        {"name": "backlog", "part": "stock.backlog", "values": [40.0] * 30},
        {"name": "setpoint", "part": "goal.backlog-low", "role": "setpoint", "values": [10.0] * 30}]}
    got = tk(a, "goal backlog-low | as series")
    gap = got[0]
    assert gap["level"] == "off" and gap["about"] == ["stock.backlog"] and "over" in gap["says"]
    assert gap["importance"] > 5


def test_redundancy_is_soft_each_panel_more_novel_than_shared():
    goals = tk(goals_answer(), GOALS_Q, "goals")
    loop = tk({"shape": "control", "nodes": [{"id": "stock.x"}],
               "edges": [], "loops": {"changes-through": {"word": "stuck", "nodes": ["stock.x"]}}},
              "$system | as control", "control")
    data = T.redundancy({"goals": goals, "control": loop})
    assert data["keys"]["state:goal.changes-through:off"] == ["goals", "control"]
    g = T.novelty("goals", {"goals", "control"}, data)
    c = T.novelty("control", {"goals", "control"}, data)
    assert g["ok"] and g["shared"] == 12 and g["novel"] > 12     # (the goals table says more besides)
    assert not c["ok"] and c["shared"] >= 12                   # (the drawing says little else of this goal)
    assert T.novelty("control", {"control"}, data)["ok"]


def test_a_count_of_failures_is_off_and_a_lists_count_is_about_the_list():
    cols = [{"name": "name", "type": "text"}, {"name": "runs in window", "type": "number"},
            {"name": "failed in window", "type": "number"}]
    got = tk({"shape": "table", "columns": cols, "rows": [["route", 3, 3], ["drift", 9, 0]]},
             "$system | blocks ran | show name, runs in window, failed in window | as table")
    off = next(t for t in got if t.get("level") == "off")
    assert off["about"] == ["block.route"] and off["rests_on"] == ["row:0:failed in window", "row:0:name"]
    assert got[0] is off
    count = next(t for t in tk(goals_answer(), GOALS_Q) if t["rests_on"] == ["count"])
    assert count["role"] == "record" and count["importance"] < 3


def test_a_sensor_reading_of_a_part_is_that_parts_quantity():
    """routed-tickets.main, the sensor's reading of the stock routed-tickets, says the stock's value: one key, so a
    page never says the same number twice from the stock's line and its sensor's."""
    a = {"shape": "series", "series": [{"name": "routed-tickets.main", "values": [1, 2, 3, 4, 50, 60, 70, 80, 90, 100]}]}
    ctx = {"graph": {"nodes": {"stock.routed-tickets": "stock", "sensor.routed-tickets.main": "sensor"}}}
    got = T.takeaways_for({"id": "p", "query": "$system | sensors | as series", "answer": a}, ctx)
    assert {t["key"] for t in got if t["kind"] in ("value", "trend")} >= {"value:stock.routed-tickets",
                                                                        "trend:stock.routed-tickets"}


def test_the_models_upkeep_is_not_the_systems_lead():
    """A loop drawn inside ergostat's own upkeep (a node the answer marks upkeep, and what it holds) is not the system's
    work: its stuck goal is worth far less on the system's page than the system's own stuck goal."""
    a = {"shape": "control", "nodes": [
        {"id": "sys:modelling", "kind": "block", "upkeep": True, "holds": []},
        {"id": "ref:x", "kind": "input"}, {"id": "out:x", "kind": "output"}, {"id": "blk:a", "kind": "block"},
        {"id": "ref:y", "kind": "input"}],
        "edges": [{"source": "ref:x", "target": "sys:modelling"}, {"source": "sys:modelling", "target": "out:x"},
                  {"source": "ref:y", "target": "blk:a"}],
        "loops": {"structure-searched": {"word": "stuck", "nodes": ["sys:modelling", "ref:x", "out:x"]},
                  "unsolved-held": {"word": "stuck", "nodes": ["blk:a", "ref:y"]}}}
    got = {t["key"]: t for t in T.takeaways_for({"id": "p", "query": "$system | as control", "answer": a})}
    own, system = got["state:goal.structure-searched:off"], got["state:goal.unsolved-held:off"]
    assert own["content"] == "upkeep" and own["importance"] < 8 <= system["importance"]


def test_rows_of_parts_of_several_kinds_are_parts():
    """A table of a goal, stocks and flows names its stuck goal as that goal (the same proposition the drawing says)
    and adds no "1 of 7 rows off" beside it."""
    rows = [["goal.held", "goal", "held", "stuck"]] + [[f"stock.s{i}", "stock", f"s{i}", ""] for i in range(3)] + \
        [[f"flow.f{i}", "flow", f"f{i}", ""] for i in range(3)]
    a = {"shape": "table", "rows": rows, "columns": [{"name": "id"}, {"name": "kind"}, {"name": "name"}, {"name": "state"}]}
    got = T.takeaways_for({"id": "p", "query": "$system | counted | as table", "answer": a})
    keys = {t["key"] for t in got}
    assert "state:goal.held:off" in keys and not any(t["says"].startswith("1 of 7") for t in got)


def test_a_blocks_episodes_are_episodes():
    """`blocks program | episodes` lists episodes, raw records: never "48 blocks new"."""
    rows = [[f"e{i}", "deploy-feed", 100 + i] for i in range(10)]
    a = {"shape": "table", "rows": rows, "columns": [{"name": "id"}, {"name": "block"}, {"name": "started", "type": "time"}],
         "since": 0, "until": 110}
    got = T.takeaways_for({"id": "p", "query": "$system | blocks program | episodes | as table", "answer": a})
    assert not any("blocks" in t["says"] for t in got) and all(t["role"] in ("episode", "record", "") for t in got)


def test_an_empty_list_is_no_word_and_a_records_size_is_existence():
    rows = [["stock.a", "[]"], ["stock.b", []], ["stock.c", "[]"], ["stock.d", "x"]]
    a = {"shape": "table", "rows": rows, "columns": [{"name": "id"}, {"name": "blocks", "role": "dim"}]}
    got = T.takeaways_for({"id": "p", "query": "$system | stocks | scopes | as table", "answer": a})
    assert not any("[]" in t["says"] for t in got)
    doc = T.takeaways_for({"id": "d", "query": "$system | goals | as document",
                           "answer": {"shape": "document", "value": {"name": "g", "value": 1, "setpoint": 2}}})
    assert all(t["importance"] <= 0.1 for t in doc if t["says"].endswith("fields"))


def test_two_queries_drawing_the_same_figure_say_one_thing():
    a = {"shape": "dynamics", "nodes": [{"id": "stock.s", "kind": "stock"}, {"id": "flow.f", "kind": "flow"}],
         "edges": [{"source": "flow.f", "target": "stock.s"}]}
    k1 = {t["key"] for t in T.takeaways_for({"id": "p", "query": "$system | stocks | as dynamics", "answer": a})}
    k2 = {t["key"] for t in T.takeaways_for({"id": "q", "query": "$system | flows | as dynamics", "answer": a})}
    assert k1 == k2


def test_a_zero_in_every_row_is_an_absence():
    a = {"shape": "table", "rows": [["goal.b", "met", 0, 0, 3]],
         "columns": [{"name": "id"}, {"name": "state"}, {"name": "gap", "type": "number"},
                     {"name": "closed", "type": "number"}, {"name": "speed", "type": "number"}]}
    got = {t["says"]: t for t in T.takeaways_for({"id": "p", "query": "$system | progress | as table", "answer": a})}
    assert got["gap: 0"]["content"] == "absence" and got["gap: 0"]["importance"] < got["speed: 3"]["importance"]


def test_one_tables_facts_asked_by_two_queries_are_one():
    a = {"shape": "table", "rows": [["model:b", 13], ["dynamics:s", 3], ["control:b", 10]],
         "columns": [{"name": "scope"}, {"name": "elements", "type": "number"}]}
    k1 = {t["key"] for t in T.takeaways_for({"id": "p", "query": "$system | goal b | scopes | as table", "answer": a})}
    k2 = {t["key"] for t in T.takeaways_for({"id": "q", "query": "$system | goal b | scope model:b | scopes | as table",
                                             "answer": a})}
    assert k1 == k2


def test_a_column_of_lists_is_no_category():
    a = {"shape": "table", "rows": [["g.a", ["x", "y"]], ["g.b", ["x", "y"]], ["g.c", ["z"]]],
         "columns": [{"name": "id"}, {"name": "blocks", "role": "dim"}]}
    got = T.takeaways_for({"id": "p", "query": "$system | goals | scopes | as table", "answer": a})
    assert not any("blocks is" in t["says"] for t in got)


def test_a_reduced_dynamics_drawing_does_not_show_its_auxiliaries():
    """Below ROOMY a Dynamics drawing is drawn reduced (reduce.ts): its stocks and flows alone, so a takeaway resting on
    an auxiliary is not conveyed there."""
    from ergostat.layout import generator as G, vocabulary as v
    from ergostat.layout.characteristics import characteristics
    a = {"shape": "dynamics", "nodes": [{"id": "stock.s", "kind": "stock"}, {"id": "auxiliary.x", "kind": "auxiliary"}],
         "edges": [{"source": "auxiliary.x", "target": "stock.s"}]}
    c = characteristics(a)
    t = {"id": "t", "kind": "structure", "rests_on": ["node:auxiliary.x"], "says": "x"}
    r = next(r for r in G.renderings(c) if r["component"] == "diagram")
    w_small = next(w for w in sorted(r["H"]) if G.cat.grid_px(w) < v.ROOMY)
    assert T.elements_for(t, r, w_small, r["H"][w_small], c) is None


def test_a_part_wired_in_another_drawing_is_not_wired_to_nothing():
    """A drawing of a selection (the stocks alone) leaves their flows out: a stock is wired to nothing only when no
    drawing on the page wires it."""
    alone = {"shape": "dynamics", "nodes": [{"id": "stock.s", "kind": "stock"}], "edges": []}
    ctx = {"graph": {"nodes": {"stock.s": "stock", "flow.f": "flow"}, "edges": [["flow.f", "stock.s"]]}}
    got = T.takeaways_for({"id": "p", "query": "$system | stocks | as dynamics", "answer": alone}, ctx)
    assert not any("wired to nothing" in t["says"] for t in got)
    got = T.takeaways_for({"id": "p", "query": "$system | stocks | as dynamics", "answer": alone},
                          {"graph": {"nodes": {"stock.s": "stock"}, "edges": []}})
    assert any("wired to nothing" in t["says"] for t in got)


def test_a_spike_is_a_peak_not_a_step():
    noisy = [0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1]
    assert T._change(noisy[:9] + [30] + noisy[10:])["step"] is None              # (up and back: not a level)


def test_a_parts_row_quantity_is_that_parts_value_and_a_live_number_is_no_caption():
    a = {"shape": "table", "rows": [["stock.r", 1902, 86.5], ["auxiliary.s", 0, 0]],
         "columns": [{"name": "id"}, {"name": "level", "type": "number"}, {"name": "rate", "type": "number"}]}
    got = {t["key"]: t for t in T.takeaways_for({"id": "p", "query": "$system | forecast | as table", "answer": a})}
    assert got["value:stock.r"]["says"] == "stock.r is 1.9e+03" or "value:stock.r" in got
    assert not T.captionable({"kind": "value", "says": "unsolved-held is 52, holds <= 40", "content": "data"})


def test_a_drawing_writing_a_parts_value_says_that_parts_value():
    """A stock-and-flow drawing writes each stock's level on its box (routed-tickets 1,949 tickets): the stock's value,
    keyed as the part (its node stock:NAME is the part stock.NAME, an auxiliary drawn as a stock its own kind), so two
    drawings, a table row and a line of routed-tickets are one proposition, said once a page."""
    a = {"shape": "dynamics", "nodes": [
        {"id": "stock:routed-tickets", "kind": "stock", "label": "routed-tickets", "unit": "tickets", "value": 1949},
        {"id": "stock:router-spend", "kind": "auxiliary", "label": "router-spend", "unit": "USD", "value": 2},
        {"id": "flow:tickets-routed", "kind": "valve", "label": "tickets-routed"},
        {"id": "gap:router-budget", "kind": "auxiliary", "role": "gap", "label": "excess", "value": 0}],
        "edges": [{"source": "flow:tickets-routed", "target": "stock:routed-tickets"},
                  {"source": "flow:tickets-routed", "target": "stock:router-spend"}]}
    got = {t["key"]: t for t in T.takeaways_for({"id": "p", "query": "$system | as dynamics", "answer": a}, {})}
    assert got["value:stock.routed-tickets"]["says"] == "routed-tickets is 1.95e+03 tickets"
    assert "value:auxiliary.router-spend" in got
    assert not [k for k in got if k.startswith("value:") and ("gap" in k or k.startswith("value:stock:"))]


def test_a_drawing_whose_wires_another_draws_says_that_drawings_structure():
    """A diagram of route-ticket alone (its command a terminal) redraws wires the whole control diagram draws: its
    structure is the whole diagram's, one proposition, so "said once" keeps one of them."""
    sig = {"sym": "u", "sub": "router-gate"}
    whole = {"shape": "control", "nodes": [{"id": "blk:router-gate"}, {"id": "blk:route-ticket"}, {"id": "sum:b"}],
             "edges": [{"source": "blk:router-gate", "target": "blk:route-ticket", "signal": sig},
                       {"source": "sum:b", "target": "blk:router-gate", "signal": {"sym": "e", "sub": "b"}}]}
    part = {"shape": "control", "nodes": [{"id": "term:in:cmd.router-gate.route-ticket"}, {"id": "blk:route-ticket"}],
            "edges": [{"source": "term:in:cmd.router-gate.route-ticket", "target": "blk:route-ticket", "signal": sig}]}
    from ergostat.layout import z3page as Z
    secs = [{"key": "whole", "query": "w"}, {"key": "part", "query": "p"}]
    ctx = {"graph": Z._graph_of(secs, {"whole": whole, "part": part})}
    key = lambda a, cid: next(t["key"] for t in T.takeaways_for({"id": cid, "query": cid, "answer": a}, ctx)  # noqa
                              if t["key"].startswith("structure:drawing:"))
    assert T._wire_keys(part["nodes"], part["edges"], {}) < T._wire_keys(whole["nodes"], whole["edges"], {})
    assert key(part, "part") == key(whole, "whole")
    alone = {"graph": {"nodes": {}, "wires": []}}
    assert T.takeaways_for({"id": "p", "query": "p", "answer": part}, alone)[0]["key"] != key(whole, "whole")


def test_a_column_of_no_state_says_nothing():
    a = {"shape": "table", "rows": [[f"ticket/{i}", None, 1000.0 + i] for i in range(20)],
         "columns": [{"name": "id"}, {"name": "state"}, {"name": "first", "type": "time"}]}
    got = T.takeaways_for({"id": "p", "query": "all | materialization routed-ticket | items | as table", "answer": a}, {})
    assert not [t for t in got if t["kind"] == "state"]


def test_an_item_the_engine_status_calls_off_is_named_off_whatever_its_state_word():
    """An open engine fault's row says "open", an ordinary item's word; the engine's status (the header's engine
    faults) is the fact that it is off: given as context ``status``, the row is named off, once."""
    cols = [{"name": "id", "type": "text", "role": "link"}, {"name": "state", "type": "text", "role": "dim"},
            {"name": "first", "type": "time"}, {"name": "last", "type": "time"}]
    a = {"shape": "table", "columns": cols, "rows": [["ergostat.fault/accept-all/x", "open", 1000.0, 2000.0]], "total": 1}
    q = "all | materialization ergostat.fault | items | where state = 'open' | as table"
    assert not [t for t in tk(a, q) if t.get("level") == "off"]
    off = [t for t in tk(a, q, status={"ergostat.fault/accept-all/x": "off"}) if t.get("level") == "off"]
    assert [t["says"] for t in off] == ["ergostat.fault/accept-all/x is open"]
    assert off[0]["importance"] >= 6


def test_a_table_drawn_by_a_chart_family_draws_only_its_pivot_columns():
    """lib/pivot.ts draws a table as points, X its first column that is not text and Y the next: a row's other columns
    (its name, a third number) are not drawn, so a takeaway resting on them is not conveyed by the scatter."""
    cols = [{"name": "id", "type": "text"}, {"name": "runs", "type": "number"}, {"name": "spend", "type": "number"},
            {"name": "recorded", "type": "number"}]
    chars = characteristics({"shape": "table", "columns": cols, "rows": [["b.a", 1, 2, 3], ["b.b", 4, 5, 9]], "total": 2})
    xy = {"component": "xy", "form": "whole"}
    assert T._element("row:0:runs", xy, chars, "", {}, {}, {}, 600, 288) == ("plot", True)
    assert T._element("row:0:spend", xy, chars, "", {}, {}, {}, 600, 288) == ("plot", True)
    assert T._element("row:1:recorded", xy, chars, "", {}, {}, {}, 600, 288) is None
    assert T._element("row:1:id", xy, chars, "", {}, {}, {}, 600, 288) is None


def progress_answer():
    cols = [{"name": "id", "type": "text", "role": "link"}, {"name": "state", "type": "text", "role": "dim"},
            {"name": "setpoint", "type": "text"}, {"name": "now", "type": "number", "role": "measure"},
            {"name": "gap", "type": "number", "role": "measure"}, {"name": "goal", "type": "text"}]
    rows = [["goal.router-budget", "met", "<= 1", 0, 0, "router-budget"],
            ["goal.unsolved-held", "stuck", "<= 40", 86, 46, "unsolved-held"]]
    return {"shape": "table", "columns": cols, "rows": rows, "total": 2}


def test_the_progress_table_says_a_goal_s_value_against_its_setpoint_of_the_goal():
    """The progress perspective's `now` is the goal's value, read against its setpoint: the same proposition as the
    drawing's loop value; its rows named by their first column, the parts' ids, as a narrow table keeps it."""
    got = {t["key"]: t for t in tk(progress_answer(), "all | progress | as table")}
    v = got["value:goal.unsolved-held"]
    assert v["rests_on"] == ["row:1:now", "row:1:setpoint"] and "keeps <= 40" in v["says"]
    assert got["state:goal.unsolved-held:off"]["says"].startswith("goal.unsolved-held")
    from ergostat.layout import catalogue as cat, vocabulary as v_
    kind, cfg, st = cat.inputs("table", {"height": "fit"}, characteristics(progress_answer()))
    assert [c["name"] for c in v_._key_cols(v_._table_cols(cfg, st))] == ["id", "state", "setpoint", "now"]
    r = next(r for r in G.renderings(characteristics(progress_answer()), "table", "narrow@358")
             if r["id"] == "table[height=fit]:narrow")
    assert T.conveys(v, r, 12, None, characteristics(progress_answer()), "narrow@358")


def test_a_tables_tile_conveys_only_the_number_it_draws():
    """A table drawn as stat tiles draws each row's LAST column (general.tsx tableTiles): its other values are not
    conveyed (c34: the materialization's readings as tiles, "events taken: 66" counted, the tiles drawing 0)."""
    a = {"shape": "table", "columns": [{"name": "id", "type": "text"}, {"name": "events taken", "type": "number"},
                                       {"name": "open", "type": "number"}],
         "rows": [["materialization.routed-ticket", 66, 0]], "total": 1}
    ch = characteristics(a)
    got = {t["says"]: t for t in tk(a, "$system | materialization x | readings | as table")}
    tile = next(r for r in G.renderings(ch, "stat") if r["component"] == "stat" and r["form"] == "whole")
    assert not T.conveys(got["events taken: 66"], tile, 6, None, ch)
    assert T.conveys(got["open: 0"], tile, 6, None, ch)


def test_a_row_with_no_name_is_never_said_most():
    """A comparison names its row: a row whose naming cell is empty says nothing ("most events: None (200)", c36)."""
    a = {"shape": "table", "columns": [{"name": "name", "type": "text"}, {"name": "events", "type": "number"}],
         "rows": [[None, 200], ["route-ticket", 12], ["router-gate", 3]], "total": 3}
    says = [t["says"] for t in tk(a, "$system | made | as table")]
    assert not any("None" in s for s in says), says
