"""A gated block's pacing (SPEC §9.3, *Pacing*): ``pacing: auto`` lets a block a goal gates run again soon after the
count from events its goal reads moves (a quarter of its every:, at least 30 s), its every: the heartbeat; ``clock`` (the
default) is every: alone. Never faster on a polled level, for an untrusted block, or while its runs fail."""

import textwrap

from ergostat import model as mdl
from ergostat.spec import pacing, read
from ergostat.spec.engine import Engine
from ergostat.spec.explain import Explainer
from ergostat.store import Project

MODEL = """
name: t
materializations:
  ticket:
    query: key.startswith('ticket/')
    fields:
      state:
        values: [open, done]
stocks:
  backlog:
    sensor: {materialization: ticket, state: open, every: 1m}
  disk:
    sensor: {run: echo 1, every: 1m}
flows:
  done: {from: backlog}
  freed: {from: disk}
goals:
  short:
    stock: backlog
    hold: "<= 5"
  roomy:
    stock: disk
    hold: "<= 80"
blocks:
  work:
    type: program
    goal: short
    every: 10m
    run: "true"
    out: flow.done
    PACING
  clean:
    type: program
    goal: roomy
    every: 10m
    run: "true"
    out: flow.freed
    pacing: auto
"""


def spec_of(tmp_path, pacing_line="pacing: auto"):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL).replace("PACING", pacing_line))
    return read(tmp_path / "ergostat.yaml")


def test_auto_holds_on_a_count_from_events_and_not_on_a_polled_level(tmp_path):
    spec, probs = spec_of(tmp_path)
    e = pacing.effective(spec, spec.blocks["work"])
    assert e["pacing"] == "auto" and e["spacing"] == 150.0 and [str(r) for r in e["counts"]] == ["stock.backlog"]
    c = pacing.effective(spec, spec.blocks["clean"])
    assert c["pacing"] == "clock" and "not counted from events" in c["why"]
    assert [p.code for p in probs if p.code == "pacing-no-effect"] == ["pacing-no-effect"], \
        "auto written where it does nothing is noted; nothing else is said of pacing"
    assert not [p for p in probs if p.level == "error"]


def test_the_default_is_the_clock_and_check_says_nothing(tmp_path):
    spec, probs = spec_of(tmp_path, "")
    assert pacing.DEFAULT == "clock"
    assert pacing.effective(spec, spec.blocks["work"])["pacing"] == "clock"
    assert not [p for p in probs if "pacing" in p.code and p.about != "block.clean"]
    _, bad = spec_of(tmp_path, "pacing: fast")
    assert [p.code for p in bad if p.level == "error"] == ["bad-pacing"]


def test_spacing_is_a_quarter_of_every_within_its_bounds():
    assert pacing.spacing(600) == 150 and pacing.spacing(60) == 30 and pacing.spacing(10) == 10
    assert pacing.spacing(7200) == 1800


def engine(tmp_path, line="pacing: auto"):
    spec_of(tmp_path, line)
    e = Engine(Project(mdl.load(tmp_path)), say=lambda s: None)
    return e


def test_a_moved_count_shortens_the_gap_and_nothing_moved_keeps_it(tmp_path):
    e = engine(tmp_path)
    b = e.spec.blocks["work"]
    e.signals["stock.backlog"] = 9.0
    e.pace_seen["work"] = {"stock.backlog": 9.0}
    assert e.paced(b, 600.0) == 600.0, "nothing moved: its every:, as under the clock"
    e.signals["stock.backlog"] = 10.0
    assert e.paced(b, 600.0) == 150.0, "its count moved since its last run began: its spacing"
    e.guard.rows["work"] = {"n": 1, "at": 0.0}
    assert e.paced(b, 600.0) == 600.0, "failing: paced by its clock again (the run guard's back-off on top)"
    e.guard.rows.pop("work")
    assert e.paced(b, 900.0) == 900.0, "a floor over its every: (an untrusted one's) holds"
    clean = e.spec.blocks["clean"]
    e.signals["stock.disk"] = 99.0
    assert e.paced(clean, 600.0) == 600.0, "a polled level never changes its pacing"
    e.close()


def test_clock_keeps_the_gap_whatever_moves(tmp_path):
    e = engine(tmp_path, "pacing: clock")
    e.signals["stock.backlog"] = 10.0
    e.pace_seen["work"] = {"stock.backlog": 1.0}
    assert e.paced(e.spec.blocks["work"], 600.0) == 600.0
    e.close()


def test_explain_and_the_blocks_view_say_the_effective_pacing(tmp_path):
    from ergostat import blockdiagram as bd
    spec, _ = spec_of(tmp_path)
    text = Explainer(spec).block("work")
    assert ("Pacing: paced auto: as stock backlog moves (counted from events) at most every 2.5 minutes, and at least "
            "every 10 minutes while its gate is open (its heartbeat).") in text
    assert "Pacing: paced by the clock (the goals that gate it are not counted from events" in Explainer(spec).block("clean")
    spec2, _ = spec_of(tmp_path, "")
    assert "Pacing: paced by the clock (the default): at most every 10 minutes while commanded." in \
        Explainer(spec2).block("work")
    nodes = {n["id"]: n for n in bd.diagram(mdl.load(tmp_path))["nodes"]}
    assert dict(nodes["blk:work"]["rows"])["pacing"].startswith("paced by the clock (the default)")
