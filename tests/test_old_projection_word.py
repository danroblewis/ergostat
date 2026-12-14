"""The old word for a materialization, "projection" (renamed 2026-12-13), is still read where it comes in (ergostat/
oldwords.py): a model file, a template's parameter, the query languages, an address, a flag, a recorded event, a reading.
Everything past that knows the new word alone, and nothing recorded is written again."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from ergostat import model as mdl
from ergostat import oldwords
from ergostat.cli import main
from ergostat.library.run import common
from ergostat.modelquery.parse import parse
from ergostat.numbers import requests as rq
from ergostat.numbers import yamledit as ye
from ergostat.query import parse as qp
from ergostat.segments import Segments
from ergostat.spec import items as its
from ergostat.spec import read
from ergostat.store import Events, Project
from ergostat.understanding import signature

OLD = """\
name: old
projections:
  ticket:
    query: key.startswith('ticket/')
    fields:
      state:
        values: [new, done]
      projection: {}
    relations:
      parent: {projection: ticket}
    events:
      opened:
        when: type == 'ticket.opened'
        projection: data.projection
        state: set('new')
  projection:
    query: key.startswith('projection/')
    fields:
      state:
        values: [made]
stocks:
  open: {unit: tickets, sensor: {projection: ticket, state: new}}
dashboards:
  board:
    panels:
      - title: The projection
        kind: table
        query: {sql: "select projection, count(*) as n from item_list where projection = 'ticket' group by projection"}
"""
NEW = OLD.replace("\nprojections:", "\nmaterializations:").replace("{projection: ticket", "{materialization: ticket")


def spec_of(d, text: str):
    d.mkdir(exist_ok=True)
    (d / "ergostat.yaml").write_text(text)
    return read(d / "ergostat.yaml", extremes=False)


def of(problems, code: str) -> list:
    return [x for x in problems if x.code == code]


# ---- the model's files

def test_an_old_model_file_is_read_as_the_new_with_one_note(tmp_path):
    old, said = spec_of(tmp_path / "a", OLD)
    new, quiet = spec_of(tmp_path / "b", NEW)
    assert not [x for x in said if x.level == "error"], said
    note, = of(said, "old-word")
    assert note.level == "note" and "projections: is the old word for materializations:" in note.message
    assert note.where.line == 2 and not of(quiet, "old-word")
    assert set(old.items) == set(new.items) >= {"ticket", "projection"}          # (a thing of the owner's so named keeps its name)
    assert old.items["ticket"].definition() == new.items["ticket"].definition() and "projection" in repr(old.items["ticket"])
    assert old.stocks["open"].sensors["main"].items == new.stocks["open"].sensors["main"].items


def test_both_words_in_one_file_is_an_error_that_says_so(tmp_path):
    _, said = spec_of(tmp_path, OLD + "materializations:\n  other: {query: \"key.startswith('other/')\"}\n")
    err, = of(said, "both-words")
    assert err.level == "error" and "projections: and materializations: are both written" in err.message
    assert err.where.line == 2


def test_check_rewrites_the_old_keys_only_when_asked(tmp_path, capsys):
    f = tmp_path / "ergostat.yaml"
    f.write_text(OLD)
    assert main(["-C", str(tmp_path), "check", "--migrate-queries"]) == 0
    assert "+ materializations:" in capsys.readouterr().out and f.read_text() == OLD
    assert main(["-C", str(tmp_path), "check", "--migrate-queries", "--write"]) == 0
    text = f.read_text()
    assert "\nmaterializations:\n  ticket:" in text and "sensor: {materialization: ticket, state: new}" in text
    assert "parent: {materialization: ticket}" in text
    assert "      projection: {}" in text and "        projection: data.projection" in text and "\n  projection:\n" in text
    assert not of(read(f, extremes=False)[1], "old-word")


def test_an_entry_added_to_an_old_file_goes_under_its_old_heading(tmp_path):
    f = tmp_path / "ergostat.yaml"
    f.write_text("projections:\n  a: {}\nstocks:\n  b: {}\n")
    text = ye.apply(ye.add_entries(f, "materializations", [["  c: {}"]]))
    assert text == "projections:\n  a: {}\n  c: {}\nstocks:\n  b: {}\n"


def test_a_templates_parameter_by_its_old_name(tmp_path):
    use = "name: t\nuses:\n  asks:\n    use: re-ping\n    with: {%s: ask}\n"
    old, said = spec_of(tmp_path / "a", use % "projection")
    new, _ = spec_of(tmp_path / "b", use % "materialization")
    assert not [x for x in said if x.level == "error"], said
    assert "ask" in old.items and set(old.items) == set(new.items)


def test_a_materialization_of_ergostats_own_events_reads_their_field_as_it_is_now(tmp_path):
    body = """\
name: own
projections:
  held:
    key: data.projection
    query: type == 'ergostat.lease.renewed'
    fields: {n: {type: number}}
  theirs:
    key: data.projection
    query: type == 'chart.drawn'
"""
    f = tmp_path / "ergostat.yaml"
    f.write_text(body)
    from ergostat.spec.load import load
    got = load(f).sections["materializations"]
    assert got["held"]["key"] == "data.materialization" and got["theirs"]["key"] == "data.projection"


# ---- the query languages

def test_a_model_query_in_the_old_words():
    old, new = parse("all | projections open | as table"), parse("all | materializations open | as table")
    assert [s.name for s in old.steps] == [s.name for s in new.steps]
    got = parse("all | projection projection | states")
    step = got.steps[0]
    assert step.name == "materialization" and "projection" in repr(step.args) and "materialization" not in repr(step.args)


@pytest.mark.parametrize("old, new", [
    ("select projection from item_list i", "select materialization from item_list i"),
    ("select i.projection from forecast_projections f join item_list i", "select i.materialization from forecast_materializations f join item_list i"),
    ("select 1 where :projection is null or field = 'projection'", "select 1 where :materialization is null or field = 'projection'"),
    ("select kind as projection from item_list order by projection", "select kind as projection from item_list order by projection"),
])
def test_sql_in_the_old_words(old, new):
    assert oldwords.sql(old) == new and oldwords.sql(new) == new


def test_old_sql_names_still_answer(tmp_path):
    from ergostat.datasources import sql
    p = Project(mdl.load(spec_file(tmp_path)))
    p.events.add("ticket.opened", item="ticket/1", source="desk", data={})
    for text in ("select projection, count(*) from item_list where projection = 'ticket' group by projection",
                 "select count(*) from model_projections", "select count(*) from projection_steps",
                 "select count(*) from projection_events"):
        _, rows = sql.rows(p, p.model.spec, text, {}, 10.0)
        assert rows, text
    _, rows = sql.rows(p, p.model.spec, "select projection, count(*) from item_list where projection = 'ticket' group by projection", {}, 10.0)
    assert [tuple(r) for r in rows] == [("ticket", 1)]


def test_a_models_sql_in_the_old_words_passes_the_check_of_its_columns(tmp_path):
    """A SQL sensor's and a goal's columns are checked when the model is read, before any source translates them."""
    sql = "SELECT count(*) FROM item_fields WHERE %s = 'gap' AND field = 'size'"
    body = ("name: t\nstocks:\n  sizes:\n    sensor: {query: {source: sql, sql: \"%s\"}, every: 5s}\n"
            "goals:\n  few: {query: \"%s\", source: sql, hold: '<= 4'}\n")
    f = tmp_path / "ergostat.yaml"
    for col, bad in (("projection", False), ("materialization", False), ("no_such", True)):
        f.write_text(body % (sql % col, sql % col))
        errors = [p for p in read(f)[1] if p.level == "error"]
        assert bool(errors) == bad, (col, [str(p) for p in errors])


def spec_file(tmp_path):
    f = tmp_path / "ergostat.yaml"
    f.write_text(NEW)
    return f


def test_promql_and_events_in_the_old_words():
    assert oldwords.promql('${projection_metric}_items{stock="projections-drifting"} + projection_error') == \
        '${materialization_metric}_items{stock="materializations-drifting"} + projection_error'
    assert oldwords.events("source == 'projection:gap'") == "source == 'materialization:gap'"
    assert oldwords.events("type == 'ergostat.lease.renewed' and data.projection == 'gap'").endswith("data.materialization == 'gap'")
    assert oldwords.events("type == 'chart.drawn' and data.projection == 'x'").endswith("data.projection == 'x'")


def test_a_generated_querys_old_keys():
    def q(word, plural):
        return {"queries": [{"id": "a", "source": "model", "text": "all", "params": {word: "gap"}},
                            {"id": "b", "source": "sql", "text": f"select {word} from {word}_steps", "params": {word: "gap"}}]}
    assert qp.parse(q("projection", "projections")) == qp.parse(q("materialization", "materializations"))


# ---- addresses, flags and tools

def test_an_old_api_address_and_an_old_flag():
    u = urlsplit(oldwords.url("/api/projections/gap/review?projection=gap&projections=a,b&q=projection%3D1"))
    assert u.path == "/api/materializations/gap/review"
    assert parse_qs(u.query) == {"materialization": ["gap"], "materializations": ["a,b"], "q": ["projection=1"]}
    assert oldwords.url("/api/projection-stays?x=1") == "/api/materialization-stays?x=1"
    assert oldwords.url("/projections/gap") == "/projections/gap"                  # (a page's: lib/oldWords.ts sends it on)
    assert oldwords.flags(["item", "--projection", "projection", "--batch-projection=b"]) == \
        ["item", "--materialization", "projection", "--batch-materialization=b"]
    assert oldwords.flags(["projection", "try", "projection.yaml"]) == ["materialization", "try", "projection.yaml"]
    assert oldwords.tool("projection_try", {"projection": "a"}) == ("materialization_try", {"materialization": "a"})


@pytest.mark.skipif(shutil.which("node") is None, reason="no node")
def test_an_old_call_to_the_engines_socket_names_its_materialization(tmp_path):
    from types import SimpleNamespace

    from ergostat.calls import ops
    p = Project(mdl.load(spec_file(tmp_path)))
    p.events.add("ticket.opened", item="ticket/1", source="desk", data={})
    p.events.add("made", item="projection/1", source="desk", data={})
    eng = SimpleNamespace(p=p, spec=p.model.spec)
    for key in ("projection", "materialization"):
        assert [x["id"] for x in ops.items(eng, {key: "ticket"})["items"]] == ["ticket/1"], key
        assert ops.item(eng, {"id": "ticket/1", key: "ticket"})["item"]["id"] == "ticket/1"


def test_an_old_page_address_is_sent_to_the_new(tmp_path):
    f = Path(__file__).resolve().parents[1] / "ergostat/web/ui/src/lib/oldWords.ts"
    js = f.read_text().replace("export ", "")
    js = re.sub(r": (Record<string, string>|string \| null|string|boolean)(?=[ ,)={])", "", js)
    (tmp_path / "a.js").write_text(js + """
console.log(JSON.stringify([
  newAddress("/projections/gap", ""), newAddress("/diagrams", "?view=process&projections=a%2Cb"),
  newAddress("/query", "?source=model&q=" + encodeURIComponent("all | projection gap")),
  newAddress("/query", "?source=sql&q=projection"), newAddress("/goals", "?x=1"), newAddress("/projections", "", true)]));""")
    got = json.loads(subprocess.run(["node", str(tmp_path / "a.js")], capture_output=True, text=True, check=True).stdout)
    assert got == ["/materializations/gap", "/diagrams?view=process&materializations=a%2Cb",
                   "/query?source=model&q=all+%7C+materialization+gap", None, None, None]


# ---- what is recorded

RECORDED = [("ergostat.lease.renewed", "ergostat", {"projection": "ticket", "run": "r"}, {"materialization": "ticket", "run": "r"}),
            ("ticket.state-changed", "projection:ticket", {"projection": "ticket", "fields": {"projection": 1}},
             {"materialization": "ticket", "fields": {"projection": 1}}),
            ("ticket.opened", "desk", {"projection": "x", "about": "projections.x"}, {"projection": "x", "about": "projections.x"})]


@pytest.mark.parametrize("backend", ["sqlite", "segments"])
def test_recorded_events_read_in_the_new_word_and_stay_as_recorded(tmp_path, backend):
    ev = Events(tmp_path) if backend == "sqlite" else Segments(tmp_path)
    for t, src, d, _ in RECORDED:
        ev.add(t, item="ticket/1", source=src, data=d)
    got = ev.query(n=None)
    assert [e["data"] for e in got] == [new for *_, new in RECORDED]
    assert [e["source"] for e in got] == ["ergostat", "materialization:ticket", "desk"]
    assert [e["type"] for e in ev.query(source="materialization:ticket")] == ["ticket.state-changed"]
    if backend == "sqlite":
        rows = sqlite3.connect(tmp_path / "events.db").execute("select source, data from events order by seq").fetchall()
        assert [(s, json.loads(d)) for s, d in rows] == [(s, d) for _, s, d, _ in RECORDED]
    else:
        raw = [json.loads(x) for f in (tmp_path / "events").glob("head*") for x in f.read_text().splitlines() if x.strip()]
        assert [(e["source"], e["data"]) for e in raw] == [(s, d) for _, s, d, _ in RECORDED]


def test_old_events_fold_to_the_same_items(tmp_path):
    p = Project(mdl.load(spec_file(tmp_path)))
    p.events.add("ticket.opened", item="ticket/1", source="desk", data={"projection": "mine"})
    snap = {"rollup": {"n": 2, "first": 1.0, "last": {"time": 2.0}, "projections": {"other": {"set": {"projection": 1}}}}}
    e = oldwords.event({"type": "ergostat.item.snapshot", "source": "ergostat", "data": snap, "set": {"projection": "mine"}})
    assert e["set"] == {"projection": "mine"} and e["data"]["rollup"]["materializations"] == {"other": {"set": {"projection": 1}}}
    it = its.one(p.events, p.model.spec, "ticket/1")
    assert it.state == "new" and it.fields["projection"] == "mine"


def test_a_reading_under_a_template_parts_old_name():
    assert oldwords.olds("stock/materializations-drifting") == ("stock/materializations-drifting", "stock/projections-drifting")
    assert oldwords.olds("stock/materializations") == ("stock/materializations",)
    assert oldwords.series("stock/projections-drifting") == "stock/materializations-drifting"


def test_a_programs_kept_state_from_before(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "mine", lambda instance: tmp_path)
    (tmp_path / "s.json").write_text(json.dumps({"pending": {"projections": ["gap"], "what": "revert"}}))
    with common.kept("x", "s") as mem:
        assert mem == {"pending": {"materializations": ["gap"], "what": "revert"}}


# ---- ids

def test_what_is_recorded_under_a_hash_keeps_it():
    was = hashlib.sha256(b"check|projection-not-chained|projections.gap").hexdigest()[:10]
    assert rq.rid("check", "materialization-not-chained", "materializations.gap") == was
    assert signature("model", "all | materialization gap") == signature("model", "all | projection gap") == \
        hashlib.sha1(b"model\nall | projection gap").hexdigest()[:16]
