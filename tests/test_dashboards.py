"""Named dashboards (SPEC §4f): declared under dashboards:, checked like show:, namespaced by a system's file, and
served in one request whose panels say what their own endpoints say of the same snapshot."""

import json
import shutil
import textwrap
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.cli import main
from ergostat.spec import read
from ergostat.store import Project

ROOT = Path(__file__).parent.parent

MODEL = """\
systems:
  desk:
    description: where tickets wait
    show: [stock.queue]
materializations:
  ticket:
    query: key.startswith('ticket/')
    fields:
      state:
        values: [open, doing, done]
    events:
      ticket-started:
        when: type == 'ticket.started'
        '...': data
        state: set('doing')
      ticket-done:
        when: type == 'ticket.done'
        '...': data
        state: set('done')
      other:
        when: true
        '...': data
stocks:
  queue:
    system: desk
    sensor:
      materialization: ticket
      state: [open, doing]
flows:
  closed:
    system: desk
    from: queue
    sensor:
      materialization: ticket
      entering: done
goals:
  short-queue:
    system: desk
    stock: queue
    hold: "< 5"
dashboards:
  ops:
    title: The desk
    description: where tickets wait
    window: 2h
    panels:
      - {panel: log, query: {events: "key == 'short-queue'"}, size: full}
      - {panel: time-chart, query: {model: "all | keep stock.queue, flow.closed | as series"}, size: m}
      - {panel: bars, query: {preset: materialization-stays, materialization: ticket}, size: m}
      - {panel: log, query: {events: "key == 'short-queue'"}, note: its events}
      - {panel: log, query: {events: "key == 'ticket/1'"}, size: s}
      - {panel: log, query: {events: "key == 'ticket/2'"}}
      - {panel: log, query: {events: "key == 'ticket/3'"}}
      - {panel: document, draw: {text: "Tickets are counted from their events."}}
"""


def write(tmp_path, text=MODEL, **more) -> Path:
    (tmp_path / "ergostat.yaml").write_text(text)
    for name, body in more.items():
        (tmp_path / f"{name}.yaml").write_text(textwrap.dedent(body))
    return tmp_path


def project(tmp_path, text=MODEL) -> Project:
    p = Project(mdl.load(write(tmp_path, text)))
    t = time.time() - 3000
    for i in range(6):
        p.events.add("ticket.opened", item=f"ticket/{i}", data={"title": f"t{i}"}, at=t + i)
        if i < 4:
            p.events.add("ticket.started", item=f"ticket/{i}", at=t + 600 + i)
        if i < 2:
            p.events.add("ticket.done", item=f"ticket/{i}", at=t + 1200 + i)
    return p


def errors(tmp_path, text):
    _, problems = read(write(tmp_path, text) / "ergostat.yaml")
    return [p for p in problems if p.level == "error"]


# ---- the key: loads, validates, round-trips, and its references are checked

def test_a_dashboard_loads_validates_and_round_trips(tmp_path):
    import yaml
    spec, problems = read(write(tmp_path) / "ergostat.yaml")
    assert not [p for p in problems if p.level == "error"], problems
    d = spec.dashboards["ops"]
    assert (d.title, d.description, d.window, len(d.panels)) == ("The desk", "where tickets wait", 7200.0, 8)
    from ergostat.spec.dashboards import plain
    declared = yaml.safe_load(MODEL)["dashboards"]["ops"]["panels"]
    words = {"title": "", "size": "m", "note": ""}            # what a panel says when it says nothing
    assert plain(d)["panels"] == [{**words, **x} for x in declared]          # what was written, back as written
    import jsonschema
    schema = json.loads((ROOT / "schema/ergostat.schema.json").read_text())
    v = jsonschema.Draft202012Validator(schema)
    only = {"dashboards": yaml.safe_load(MODEL)["dashboards"]}     # (safe_load is YAML 1.1: it reads on: as true)
    assert not list(v.iter_errors(only))
    bad = json.loads(json.dumps(only))
    bad["dashboards"]["ops"]["panels"][1]["colour"] = "red"
    assert list(v.iter_errors(bad))
    bad["dashboards"]["ops"]["panels"][1] = {"panel": "pie", "refs": ["stock.queue"]}
    assert list(v.iter_errors(bad))


def test_a_spec_naming_a_materialization_nope_fails_check_with_unknown_ref_at_its_line(tmp_path, capsys):
    text = MODEL.replace("materialization-stays, materialization: ticket}", "materialization-stays, materialization: nope}")
    write(tmp_path, text)
    line = next(i for i, x in enumerate(text.splitlines(), 1) if "materialization: nope" in x)
    assert main(["-C", str(tmp_path), "check", "--json"]) == 1
    found = [x for x in json.loads(capsys.readouterr().out)["found"] if x["level"] == "error"]
    assert [(x["code"], x["about"], Path(x["file"]).name, x["line"]) for x in found] == \
        [("unknown-ref", "materializations.nope", "ergostat.yaml", line)], found


LOG = "{panel: log, query: {events: \"key == 'short-queue'\"}, size: full}"


@pytest.mark.parametrize("old, new, code, about", [
    (LOG, "{panel: pie, size: full}", "bad-dashboard", ""),
    (LOG, LOG.replace("size: full", "colour: red"), "unknown-key", ""),
    ("{panel: bars, query: {preset: materialization-stays, materialization: ticket}, size: m}",
     "{panel: bars, query: {preset: materialization-stays, materialization: tickets}}",
     "unknown-ref", "materializations.tickets"),
    ("{panel: time-chart, query: {model: \"all | keep stock.queue, flow.closed | as series\"}, size: m}",
     "{panel: chart, refs: [stock.queue]}", "bad-dashboard", ""),
    ("    window: 2h", "    window: 90d", "bad-dashboard", ""),
    ("    window: 2h", "    window: .nan", "bad-duration", ""),
    ("    title: The desk", "    title: [The, desk]", "bad-dashboard", ""),
    ("{panel: log, query: {events: \"key == 'ticket/1'\"}, size: s}", "{panel: log, query: {events: \"key == 'ticket/1'\"}, size: xl}",
     "bad-dashboard", ""),
    ("    title: The desk", "    owner: me", "unknown-key", ""),
])
def test_unknown_kinds_keys_and_references_are_errors_at_their_line(tmp_path, old, new, code, about):
    text = MODEL.replace(old, new)
    assert text != MODEL
    got = errors(tmp_path, text)
    line = next(i for i, x in enumerate(text.splitlines(), 1) if new.strip() in x)
    assert [(p.code, p.about, p.where.line if p.where else None) for p in got] == [(code, about, line)], got


def test_more_than_24_panels_and_the_name_default_are_refused(tmp_path):
    text = MODEL.replace(f"      - {LOG}\n", f"      - {LOG}\n" * 18)
    assert [p.code for p in errors(tmp_path, text)] == ["bad-dashboard"]
    assert [p.code for p in errors(tmp_path, MODEL.replace("  ops:\n", "  default:\n"))] == ["bad-name"]


def test_a_dashboard_in_a_system_s_file_is_named_by_that_system(tmp_path):
    text = MODEL.replace("dashboards:", "include: [desk.yaml]\ndashboards:")
    write(tmp_path, text, desk="""\
        defaults:
          system: desk
        dashboards:
          ops:
            panels:
              - {panel: document, draw: {text: queue}}
        """)
    spec, problems = read(tmp_path / "ergostat.yaml")
    assert not [p for p in problems if p.level == "error"], problems
    assert set(spec.dashboards) == {"ops", "desk.ops"} and spec.dashboards["desk.ops"].system == "desk"
    assert spec.dashboards["desk.ops"].panels[0].params == {"draw": {"text": "queue"}}   # as written




def test_a_dashboard_changes_no_version_of_the_model(tmp_path):
    from ergostat.numbers.version import structure, whole
    a, _ = read(write(tmp_path) / "ergostat.yaml")
    b, _ = read(write(tmp_path, MODEL.split("dashboards:")[0]) / "ergostat.yaml")
    assert (structure(a), whole(a)) == (structure(b), whole(b)) and a.dashboards and not b.dashboards


# ---- the batched answer

@pytest.fixture
def live(tmp_path, monkeypatch):
    from ergostat.web import server
    monkeypatch.setattr(server, "_estimates", lambda *a, **k: None)    # a background worker's timing, out of both sides
    p = project(tmp_path)
    return server.Live(p)


def _separate(live, panel: dict, at: float):
    """What the panel's own endpoint answers, asked on its own, of the same moment (a past at: the same snapshot)."""
    from ergostat.spec.dashboards import query
    from ergostat.web.dashboard_api import PATHS
    from ergostat.web.server import api
    params = {k: v for k, v in panel.items() if k not in ("panel", "title", "size", "note")}
    path = PATHS[panel["panel"]]
    for k in [k for k in params if "{" + k + "}" in path]:     # (a path naming one thing: loops/{goal})
        path = path.replace("{" + k + "}", __import__("urllib.parse").parse.quote(str(params.pop(k)), safe=""))
    got = api(live, path, {"since": ["7200.0"], "at": [str(at)], **query(params)})
    if panel["panel"] == "materialization-model":          # (asked alone it also carries its body as written, for the editor)
        got.pop("yaml", None)
    return got


def test_one_request_answers_every_panel_as_the_separate_endpoints_do(live):
    from ergostat.web.server import api
    at = time.time() - 5

    def another(*a, **k):                                  # every panel on the dashboard's one snapshot: none asks again
        raise AssertionError("a panel asked for a snapshot of its own")
    live.snapshot = another
    got = api(live, "dashboard/ops", {"at": [str(at)]})
    del live.snapshot
    assert got["window"] == 7200.0 and got["declared"] and len(got["panels"]) == 8
    assert all("answer" in x for x in got["panels"]), [x for x in got["panels"] if "answer" not in x]
    for x in got["panels"]:
        if x["panel"]["panel"] == "document":
            assert x["answer"] == {"text": "Tickets are counted from their events."}
            continue
        if x["panel"]["panel"] == "log":                 # (an event query's: the record's events, as GET /api/events)
            assert "events" in x["answer"], x
            continue
        if x["panel"]["panel"] in ("time-chart", "bars"):  # (a component: its query's answer)
            assert x["answer"]["results"][0]["shape"] in ("series", "table"), x["answer"]
            continue
        assert x["answer"] == _separate(live, x["panel"], at), x["panel"]
    mine = got["panels"][4]["answer"]            # (its own answer, not another's)
    assert mine and {e["item"] for e in mine["events"]} == {"ticket/1"}
    listed = api(live, "dashboards", {})
    assert [(d["name"], d["panels"], d["declared"]) for d in listed] == [("default", 2, False), ("ops", 8, True)]
    assert api(live, "dashboard/nope", {}) is None


OTHER = MODEL + """\
  other:
    title: Another desk
    window: 2h
    panels:
      - {panel: log, query: {events: "key == 'ticket/2'"}}
      - {panel: time-chart, query: {model: "all | keep stock.queue, flow.closed | as series"}, size: m}
      - {panel: document, draw: {text: other words}}
      - {panel: log, query: {events: "key == 'ticket/2'"}, note: again}
"""


def test_two_dashboards_of_one_moment_each_answer_their_own_panels(tmp_path, monkeypatch):
    """Panels at one index of two dashboards, with the same parameters, of one moment: each its own endpoint's."""
    from ergostat.web import server
    from ergostat.web.server import api
    monkeypatch.setattr(server, "_estimates", lambda *a, **k: None)
    live = server.Live(project(tmp_path, OTHER))
    at = time.time() - 5
    ops = api(live, "dashboard/ops", {"at": [str(at)]})
    other = api(live, "dashboard/other", {"at": [str(at)]})
    assert ops["moment"] == other["moment"]                # one moment: the window where they could be confused
    assert [x["panel"]["panel"] for x in other["panels"]] == ["log", "time-chart", "document", "log"]
    for got in (ops, other):
        assert all("answer" in x for x in got["panels"]), got["panels"]
        for x in got["panels"]:
            if x["panel"]["panel"] not in ("document", "time-chart", "bars", "log"):
                assert x["answer"] == _separate(live, x["panel"], at), x["panel"]
    assert other["panels"][2]["answer"] == {"text": "other words"}
    assert other["panels"][0]["answer"] != ops["panels"][0]["answer"]
    assert other["panels"][3]["answer"] != ops["panels"][3]["answer"]


def test_an_unchanged_panel_is_not_sent_again(live):
    from ergostat.web.server import api
    at = str(time.time() - 5)
    first = api(live, "dashboard/ops", {"at": [at]})
    stamps = [x["stamp"] for x in first["panels"]]
    stamps[1] = "changed"
    again = api(live, "dashboard/ops", {"at": [at], "have": [",".join(stamps)]})
    assert [("answer" in x, x.get("same")) for x in again["panels"]] == \
        [(False, True), (True, None)] + [(False, True)] * 6
    assert again["panels"][1]["answer"] == first["panels"][1]["answer"]


def test_a_slow_panel_answers_pending_while_the_others_answer(live, monkeypatch):
    from ergostat.web import dashboard_api, server
    from ergostat.web.server import api
    fast, gate, calls = server._answer, __import__("threading").Event(), []
    slowed = "log"

    def slow(live_, path, q, *a, **k):                     # the first call of ticket/3's events panel: held
        if path == "events" and q.get("query") == ["key == 'ticket/3'"]:   # (the last log: kinds keeps the last)
            calls.append(1)
            if len(calls) == 1:
                gate.wait(10)
        return fast(live_, path, q, *a, **k)
    monkeypatch.setattr(server, "_answer", slow)
    began = time.monotonic()
    got = api(live, "dashboard/ops", {})
    took = time.monotonic() - began
    kinds = {x["panel"]["panel"]: x for x in got["panels"]}
    assert kinds[slowed]["pending"] and kinds[slowed]["moment"] == got["moment"] and "answer" not in kinds[slowed]
    assert all("answer" in kinds[k] for k in ("time-chart", "bars", "document")), \
        got["panels"]
    assert took < dashboard_api.BATCH + 0.5, took
    time.sleep(1.6)                                        # past a live snapshot's 1.5 s: a new one is made for others
    gate.set()                                             # worked out for the next poll, of the same moment
    deadline = time.monotonic() + 10
    while True:
        again = api(live, "dashboard/ops", {"moment": [str(got["moment"])]})
        if all("answer" in x for x in again["panels"]) or time.monotonic() > deadline:
            break
        time.sleep(0.05)
    assert again["moment"] == got["moment"] and again["at"] == got["at"]
    assert [x.get("answer") for x in again["panels"] if x["panel"]["panel"] != slowed] == \
        [x.get("answer") for x in got["panels"] if x["panel"]["panel"] != slowed]
    held = [x for x in again["panels"] if x["panel"]["panel"] == slowed][-1]
    assert {e["item"] for e in held["answer"]["events"]} == {"ticket/3"}   # answered, of the same moment


BIG = MODEL + "  big:\n    window: 2h\n    panels:\n" + "".join(
    f"      - {{panel: {k}, title: p{i}}}\n" for i, k in enumerate(["time-chart, query: {model: \"all | keep stock.queue | as series\"}", "log, query: {events: \"key == 'ticket/1'\"}", "document, draw: {text: n}"] * 8))


def test_a_dashboard_of_the_most_panels_answers_every_one_in_one_request(tmp_path, monkeypatch):
    """24 panels (the checker's cap) on an idle server: every one queued, none busy, each its own endpoint's."""
    from ergostat.spec.dashboards import MOST
    from ergostat.web import dashboard_api, server
    from ergostat.web.server import api
    monkeypatch.setattr(server, "_estimates", lambda *a, **k: None)
    monkeypatch.setattr(dashboard_api, "BATCH", 5.0)            # time is not what this test is about: the pool's room
    monkeypatch.setattr(dashboard_api, "LIMIT", 5.0)
    live = server.Live(project(tmp_path, BIG))
    at = time.time() - 5
    got = api(live, "dashboard/big", {"at": [str(at)]})
    assert len(got["panels"]) == MOST
    assert not [x for x in got["panels"] if x.get("busy") or x.get("pending") or "error" in x], got["panels"]
    for x in got["panels"]:
        if x["panel"]["panel"] == "log":                 # (an event query's: the record's events, as GET /api/events)
            assert {e["item"] for e in x["answer"]["events"]} <= {"ticket/1"}, x
        elif x["panel"]["panel"] not in ("document", "time-chart"):
            assert x["answer"] == _separate(live, x["panel"], at), x["panel"]


def test_a_full_pool_answers_busy_and_queues_nothing(live, monkeypatch):
    from ergostat.web import dashboard_api
    from ergostat.web.server import api
    monkeypatch.setattr(dashboard_api, "WAITING", 0)
    got = api(live, "dashboard/ops", {})
    assert [x.get("busy") for x in got["panels"]] == [True] * 8
    assert not dashboard_api._board(live).jobs


def test_a_moment_named_after_the_model_changed_is_answered_as_a_new_one(live):
    from ergostat.web.server import api
    first = api(live, "dashboard/ops", {"at": [str(time.time() - 5)]})
    live.mtime = ("changed", live.mtime)
    again = api(live, "dashboard/ops", {"at": [str(first["at"])], "moment": [str(first["moment"])]})
    assert again["moment"] != first["moment"]
    odd = api(live, "dashboard/ops", {"at": [str(first["at"])], "moment": ["x"]})     # not a number: a new moment,
    assert odd["at"] == first["at"]                                                   # still at the moment asked




def test_a_table_column_in_the_chip_format_is_a_model_error_saying_to_write_text(tmp_path):
    """No chips (invariant 13): a state is a word in a column; the old chip format says what to write instead."""
    row = "      - {panel: document, draw: {text: \"Tickets are counted from their events.\"}}"
    table = ("      - {panel: table, query: {sql: \"select id, state from item_list\"}, "
             "draw: {columns: [{name: id, format: text}, {name: state, format: chip}]}}")
    got = errors(tmp_path, MODEL.replace(row, row + "\n" + table))
    assert [p.code for p in got] == ["bad-dashboard"], got
    assert "chip" in got[0].message and "format: text" in got[0].message
    assert errors(tmp_path, MODEL.replace(row, row + "\n" + table.replace("format: chip", "format: text"))) == []
