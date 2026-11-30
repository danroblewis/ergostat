"""C9 Dynamics' default layout, the stock-and-flow chain (ergostat/web/ui/src/components/diagram/chain.ts), run on the
model query's answers: the main chain on one row at a fixed pitch, inflows from clouds on the left of the stock they
fill, other outflows to clouds under the chain, a long chain wrapped (each row turning back), no two stocks or labels
overlapping, no link across a stock, each loop's mark inside it, the same picture for the same model, and quick."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.store import Project
from ergostat.web.server import Live
from tests import chain_layout

pytestmark = pytest.mark.skipif(not chain_layout.available(), reason="Node or the UI's packages are not installed")

ROOT = Path(__file__).resolve().parent
NOW = time.time()
STATES = ("provisioning", "pending", "activating", "running", "deactivating", "stopping", "deprovisioning")


def model_text() -> str:
    """task's chain of seven stocks, its first flow from a cloud and its last to one, and a failure that skips four
    (tests/test_react_dynamics_options.py's chirp)."""
    stocks = "".join(f"  tasks-{s}:\n    system: chirp\n    unit: tasks\n" for s in STATES)
    flows = "  tasks-started:\n    system: chirp\n    to: tasks-provisioning\n"
    flows += "".join(f"  tasks-to-{b}:\n    system: chirp\n    from: tasks-{a}\n    to: tasks-{b}\n" for a, b in zip(STATES, STATES[1:]))
    flows += "  tasks-stopped:\n    system: chirp\n    from: tasks-deprovisioning\n"
    flows += "  tasks-failed-to-start:\n    system: chirp\n    from: tasks-pending\n    to: tasks-deprovisioning\n"
    return f"name: seven\nsystems:\n  chirp: {{}}\nstocks:\n{stocks}flows:\n{flows}"


def ask(p: Project, text: str) -> dict:
    return answer(Live(p), p, text, {"system": ""}, NOW - 3600, NOW, 60, time.monotonic() + 10, False)


@pytest.fixture(scope="module")
def graphs(tmp_path_factory):
    d = tmp_path_factory.mktemp("chain") / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    s = tmp_path_factory.mktemp("chain") / "seven"
    s.mkdir()
    (s / "ergostat.yaml").write_text(model_text())
    q = Project(mdl.load(s))
    return {"chirp": ask(p, "chirp | as dynamics"), "modelling": ask(p, "modelling | as dynamics"),
            "open": ask(p, "all | open all | as dynamics"), "seven": ask(q, "chirp | as dynamics")}


@pytest.fixture(scope="module")
def laid(graphs):
    runs = [{"graph": graphs[k]} for k in ("chirp", "modelling", "open", "seven")] + [{"graph": graphs["seven"], "perRow": 4}]
    got = chain_layout.layout(runs)
    return dict(zip(("chirp", "modelling", "open", "seven", "snake"), got))


def boxes(lay: dict) -> dict:
    return {c["id"]: c for c in lay["children"]}


def label_boxes(lay: dict) -> list[tuple[str, tuple[float, float, float, float]]]:
    return [(c["id"], (c["x"] + lb["x"], c["y"] + lb["y"], lb["width"], lb["height"])) for c in lay["children"] for lb in c.get("labels") or []]


def meet(a, b, m=0.5) -> bool:
    return a[0] < b[0] + b[2] - m and b[0] < a[0] + a[2] - m and a[1] < b[1] + b[3] - m and b[1] < a[1] + a[3] - m


def rect(c: dict) -> tuple[float, float, float, float]:
    return c["x"], c["y"], c["width"], c["height"]


def centre(c: dict) -> tuple[float, float]:
    return c["x"] + c["width"] / 2, c["y"] + c["height"] / 2


def points(e: dict) -> list[tuple[float, float]]:
    s = e["sections"][0]
    return [(p["x"], p["y"]) for p in [s["startPoint"], *s["bendPoints"], s["endPoint"]]]


def test_the_main_chain_is_one_row_left_to_right_at_a_fixed_pitch(laid):
    b = boxes(laid["modelling"])
    chain = ["stock:pending-changes", "stock:changes-testing", "stock:passed-changes", "stock:accepted-changes"]
    assert len({b[s]["y"] for s in chain}) == 1
    xs = [centre(b[s])[0] for s in chain]
    assert xs == sorted(xs)
    assert max(xs[i + 1] - xs[i] for i in range(3)) - min(xs[i + 1] - xs[i] for i in range(3)) < 1      # the rhythm
    side = ["stock:unanswered-requests", "stock:unexplained-events", "stock:model-error"]
    assert all(b[s]["y"] > b[chain[0]]["y"] + b[chain[0]]["height"] for s in side)                    # side chains below
    c = boxes(laid["chirp"])
    assert c["stock:tasks-pending"]["y"] == c["stock:tasks-running"]["y"] and c["stock:tasks-pending"]["x"] < c["stock:tasks-running"]["x"]


def test_inflows_from_clouds_come_in_on_the_left_and_outflows_go_on_or_down(laid):
    b = boxes(laid["modelling"])
    pending = b["stock:pending-changes"]
    stacked = [f"flow:changes-made-by-{x}" for x in ("drafter", "modeller", "redesigner")]
    for v in stacked:                                          # stacked on the left, each a row of its own
        assert centre(b[v])[0] < pending["x"] and b[f"cloud:{v[5:]}:in"]["x"] < b[v]["x"]
        assert pending["y"] < centre(b[v])[1] < pending["y"] + pending["height"]
    assert len({round(centre(b[v])[1]) for v in stacked}) == 3
    under = b["flow:changes-failed"], b["cloud:changes-failed:out"]          # an outflow that does not end the chain
    testing = b["stock:changes-testing"]
    assert all(testing["x"] <= centre(x)[0] <= testing["x"] + testing["width"] and x["y"] > testing["y"] + testing["height"] for x in under)
    assert under[0].get("vertical")
    c = boxes(laid["chirp"])                                   # the last stock's outflow goes on along the row
    running = c["stock:tasks-running"]
    assert c["cloud:task-stops:out"]["x"] > running["x"] + running["width"] and abs(centre(c["flow:task-stops"])[1] - (running["y"] + 29)) < 1


@pytest.mark.parametrize("name", ["chirp", "modelling", "open", "seven", "snake"])
def test_no_stock_or_label_overlaps_anything(laid, name):
    lay = laid[name]
    kinds = {c["id"]: c["id"].split(":", 1)[0] for c in lay["children"]}
    stocks = [rect(c) for c in lay["children"] if kinds[c["id"]] == "stock"]
    assert not any(meet(a, b) for i, a in enumerate(stocks) for b in stocks[i + 1:])
    labels = label_boxes(lay)
    assert not any(meet(a, b) for i, (_, a) in enumerate(labels) for _, b in labels[i + 1:]), "two labels overlap"
    for c in lay["children"]:                                  # nor a part (a valve's label beside its own bowtie)
        for owner, lb in labels:
            if owner != c["id"] and kinds[c["id"]] in ("stock", "cloud", "desired", "gap"):
                assert not meet(rect(c), lb), f"{owner}'s label on {c['id']}"


@pytest.mark.parametrize("name", ["chirp", "modelling", "open", "seven", "snake"])
def test_no_link_runs_across_a_stock(laid, name, graphs):
    lay = laid[name]
    g = graphs["seven" if name == "snake" else name]
    ends = {e["id"]: (e["source"], e["target"]) for e in g["edges"]}
    stocks = {c["id"]: rect(c) for c in lay["children"] if c["id"].startswith("stock:")}
    for e in lay["edges"]:
        pts = points(e)
        for sid, (x, y, w, h) in stocks.items():
            inner = (x + 1, y + 1, w - 2, h - 2)
            for p, q in zip(pts, pts[1:]):
                seg = (min(p[0], q[0]), min(p[1], q[1]), abs(p[0] - q[0]) + 0.01, abs(p[1] - q[1]) + 0.01)
                assert not meet(seg, inner, 0), f"{e['id']} runs across {sid}" + (" (its own end)" if sid in ends[e["id"]] else "")


def test_links_are_orthogonal(laid):
    for name in ("modelling", "open"):
        for e in laid[name]["edges"]:
            if e.get("ortho"):
                pts = points(e)
                assert all(p[0] == q[0] or p[1] == q[1] for p, q in zip(pts, pts[1:])), e["id"]


def test_a_long_chain_wraps_each_row_turning_back(laid):
    b = boxes(laid["snake"])
    states = ("provisioning", "pending", "activating", "running", "deactivating", "stopping", "deprovisioning")
    s = [b[f"stock:tasks-{x}"] for x in states]
    assert len({c["y"] for c in s[:4]}) == 1 and len({c["y"] for c in s[4:]}) == 1 and s[4]["y"] > s[0]["y"]
    xs = [centre(c)[0] for c in s]
    assert xs[:4] == sorted(xs[:4]) and xs[4:] == sorted(xs[4:], reverse=True) and xs[3] == xs[4]    # it turns back
    assert b["flow:tasks-to-deactivating"].get("vertical")                                           # down at the turn
    default = boxes(laid["seven"])                             # unasked, the row is as long as fits the width
    assert len({default[f"stock:tasks-{x}"]["y"] for x in states}) <= 2


def test_the_same_model_lays_out_the_same(graphs, laid):
    again = chain_layout.layout([{"graph": graphs["modelling"]}])[0]
    for k in ("children", "edges", "width", "height"):
        assert again[k] == laid["modelling"][k]


def test_a_loop_s_mark_is_inside_it_clear_of_everything(graphs):
    g = graphs["modelling"]
    loop = next(lp for lp in g["causalLoops"] if lp["name"] == "changes-testing")
    marks = [{"id": "m", "parts": loop["nodes"]}]
    lay = chain_layout.layout([{"graph": g, "marks": marks}])[0]
    at = lay["spots"]["m"]
    b = boxes(lay)
    parts = [b[p] for p in loop["nodes"]]
    assert min(c["x"] for c in parts) - 60 <= at["x"] <= max(c["x"] + c["width"] for c in parts) + 60
    mark = (at["x"] - 60, at["y"] - 8, 120, 16)
    assert not any(meet(mark, rect(c)) for c in lay["children"]) and not any(meet(mark, lb) for _, lb in label_boxes(lay))


def test_a_goal_on_an_auxiliary_draws_actual_gap_then_desired_neither_link_through_the_other():
    """A goal on an auxiliary (oldest-task-running ≤ 45m): the actual, its excess, then the desired level, side by side
    in the band, so the actual's + link and the desired's − link each reach the excess alone (the engineer found the
    actual's link drawn through the desired's label, which read as the desired's sign)."""
    nodes = [{"id": "stock:running", "kind": "stock", "label": "running", "unit": "tasks", "valueText": "19"},
             {"id": "flow:in", "kind": "valve", "label": "in", "rate": 1, "rateText": "1/h"},
             {"id": "cloud:in", "kind": "cloud", "label": ""},
             {"id": "stock:oldest", "kind": "auxiliary", "label": "oldest", "valueText": "0.629", "unit": "hours"},
             {"id": "desired:g", "kind": "auxiliary", "label": "desired oldest", "role": "desired", "of": "oldest", "valueText": "45m"},
             {"id": "gap:g", "kind": "auxiliary", "label": "excess oldest", "role": "gap", "of": "oldest", "valueText": "0"}]
    edges = [{"id": "pipe:a", "kind": "pipe", "source": "cloud:in", "target": "flow:in"},
             {"id": "pipe:b", "kind": "pipe", "source": "flow:in", "target": "stock:running"},
             {"id": "connector:stock:running->stock:oldest", "kind": "connector", "source": "stock:running", "target": "stock:oldest", "polarity": "+"},
             {"id": "connector:stock:oldest->gap:g", "kind": "connector", "source": "stock:oldest", "target": "gap:g", "polarity": "+"},
             {"id": "connector:desired:g->gap:g", "kind": "connector", "source": "desired:g", "target": "gap:g", "polarity": "-", "goalSeeking": True}]
    [lay] = chain_layout.layout([{"graph": {"nodes": nodes, "edges": edges}}])
    b = boxes(lay)
    assert centre(b["stock:oldest"])[0] < centre(b["gap:g"])[0] < centre(b["desired:g"])[0]
    for e in lay["edges"]:
        if not e["id"].startswith("connector:"):
            continue
        pts = points(e)
        for aux in ("stock:oldest", "desired:g", "gap:g"):
            if aux in e["id"]:
                continue
            x, y, w, h = rect(b[aux])
            for p, q in zip(pts, pts[1:]):
                seg = (min(p[0], q[0]), min(p[1], q[1]), abs(p[0] - q[0]) + 0.01, abs(p[1] - q[1]) + 0.01)
                assert not meet(seg, (x + 1, y + 1, w - 2, h - 2), 0), f"{e['id']} runs through {aux}"


def test_a_few_hundred_parts_lay_out_at_once():
    """A chain of 80 stocks, each with an inflow from a cloud and an outflow to one, a link from each stock to its next
    flow: 560 parts and over 700 lines."""
    nodes, edges = [], []
    for i in range(80):
        nodes.append({"id": f"stock:s{i}", "kind": "stock", "label": f"s{i}", "unit": "things", "valueText": "1"})
        for kind, cl in (("in", f"cloud:i{i}"), ("out", f"cloud:o{i}")):
            v = f"flow:{kind}{i}"
            nodes += [{"id": v, "kind": "valve", "label": v[5:], "rate": 1, "rateText": "1/h"}, {"id": cl, "kind": "cloud", "label": ""}]
            a, b = (cl, f"stock:s{i}") if kind == "in" else (f"stock:s{i}", cl)
            edges += [{"id": f"pipe:{a}->{v}", "kind": "pipe", "source": a, "target": v}, {"id": f"pipe:{v}->{b}", "kind": "pipe", "source": v, "target": b}]
        if i:
            v = f"flow:m{i}"
            nodes.append({"id": v, "kind": "valve", "label": v[5:], "rate": 1, "rateText": "1/h"})
            edges += [{"id": f"pipe:s{i - 1}->{v}", "kind": "pipe", "source": f"stock:s{i - 1}", "target": v},
                      {"id": f"pipe:{v}->s{i}", "kind": "pipe", "source": v, "target": f"stock:s{i}"},
                      {"id": f"connector:s{i - 1}->{v}", "kind": "connector", "source": f"stock:s{i - 1}", "target": v, "polarity": "+"}]
    g = {"kind": "dynamics", "nodes": nodes, "edges": edges, "open": []}
    lay = chain_layout.layout([{"graph": g}])[0]
    assert len(lay["children"]) == len(nodes) and len(lay["edges"]) == len(edges)
    assert lay["ms"] < 1500, f"{lay['ms']:.0f} ms"
