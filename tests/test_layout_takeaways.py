"""The takeaway generator (ergostat/layout/takeaways.py; docs/solver/TAKEAWAYS.md): propositions made true by the
answer, rated by kind, role and surprise, with content awareness (a list of ids rates low however many cells it has),
and conveyed by a rendering only when the elements they rest on are drawn, in view and legible."""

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
    ids = tk(ids_answer(), "all | projection instance | items | first 20 | as table", "items")
    assert ids and max(t["importance"] for t in ids) < 3 < top["importance"]
    count = next(t for t in ids if t["rests_on"] == ["count"])
    assert count["content"] == "identifier"


def test_more_cells_of_ids_do_not_rate_higher():
    small = tk(ids_answer(5, 5), "all | projection x | items | as table")
    big = tk(ids_answer(200, 200), "all | projection x | items | as table")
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


def test_an_empty_answer_has_no_takeaways_and_the_page_subject_adds_surprise():
    assert tk({"shape": "table", "columns": [{"name": "a"}], "rows": []}, "x | as table") == []
    plain = tk(goals_answer(), GOALS_Q)
    focus = tk(goals_answer(), GOALS_Q, subject=["goal.fields-profiled"])
    p = next(t for t in plain if t["about"] == ["goal.fields-profiled"])
    f = next(t for t in focus if t["about"] == ["goal.fields-profiled"])
    assert f["importance"] == p["importance"] + T.SURPRISE["subject"]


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
