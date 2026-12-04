"""What is written inside a block (docs/bible/proposals/block-symbols.md, the first build, section 11): each block's mark
and its source (marks.py), decided once and read by both drawings, the whole Blocks view and the loop row; a resident's
f(x, ·) with its reset; an agent stepping a setting by its error alone Σ f(e_k), K_i z/(z − 1) only with gain:; the
corrected sketch table; an identified law that does not revert when a window has no fit; marks as maths trees, never a
caret or an underscore."""

from __future__ import annotations

import types
from pathlib import Path

import pytest

from ergostat import blockdiagram as B
from ergostat import marks as M
from ergostat.modelquery.control import marks_of, verb
from ergostat.spec import read

ROOT = Path(__file__).resolve().parent.parent
ZOO = ROOT / "docs" / "bible" / "proposals" / "block-symbols" / "zoo.yaml"
RESIDENT = ROOT / "examples" / "resident-integrator" / "ergostat.yaml"
AWS = ROOT / "examples" / "aws-sim" / "ergostat.example.yaml"


def drawn(path_or_spec, snap=None) -> dict[str, dict]:
    spec = read(path_or_spec)[0] if isinstance(path_or_spec, Path) else path_or_spec
    g = B.diagram(types.SimpleNamespace(spec=spec), snap)
    return {n["id"]: n for n in g["nodes"]}


def spec_of(tmp_path, text: str):
    f = tmp_path / "ergostat.yaml"
    f.write_text(text)
    spec, probs = read(f)
    assert [p for p in probs if p.level == "error"] == []
    return spec


# the zoo: one block of every built-in type (the proposal's zoo.yaml), each with its mark and the mark's source
ZOO_MARKS = {
    "relay": ("relay", "declared"),                    # onoff with until: the relay with its band
    "pump": ("f", "structural"),                       # a program: its own map
    "pctl": ("Kp", "declared"),
    "lim": ("saturation", "declared"),
    "dl": ("delay", "declared"),
    "server": ("f", "structural"),
    "triager": ("f", "structural"),                    # a person
    "fixer": ("f", "structural"),                      # an AI run
    "classifier": ("narrow", "structural"),            # a narrow AI: f-hat
    "hiring": ("f", "structural"),
    "hpa": ("saturation", "declared"),                 # a declared HPA law
    "lk": ("lookup", "declared"),
    "sel": ("select", "declared"),
    "ex": ("expr", "declared"),
    "worker2": ("f", "structural"),
    "errs-none-drift": ("cusum", "declared"),          # its own sketch, not a relay
    "util-half-adapt": ("integral", "declared"),       # adapt's integral: K_i z/(z − 1), sampled
    "keep-backlog-low": ("ideal-relay", "structural"),  # ergostat's own keep-* relays
    "keep-errs-none": ("ideal-relay", "structural"),
    "keep-queue-short": ("relay", "structural"),       # its goal's tolerance: a band
}


@pytest.mark.parametrize("block, want", sorted(ZOO_MARKS.items()))
def test_each_zoo_block_has_its_mark_and_its_source(block, want):
    m = drawn(ZOO)[f"blk:{block}"]["mark"]
    assert (m["key"], m["source"]) == want
    assert m["said"]
    assert m["math"] is not None or m["sketch"] is not None


def test_the_corrected_sketch_table():
    nodes = drawn(ZOO)
    sk = {k[4:]: n["mark"]["sketch"] for k, n in nodes.items() if k.startswith("blk:")}
    assert sk["errs-none-drift"] == "cusum"                         # was a relay
    assert sk["lk"] == {"points": [[0.0, 0.0], [100.0, 10.0]]}      # its own table, not a generic S-curve
    assert sk["sel"] is None and sk["ex"] is None                   # was a static curve: max, and its expression
    assert M.text(nodes["blk:sel"]["mark"]["math"]) == "max"
    assert M.text(nodes["blk:ex"]["mark"]["math"]) == "a·2"
    assert sk["util-half-adapt"] is None and sk["dl"] is None        # linear: their transfer functions


def test_linear_marks_are_trees_with_raised_sub_and_superscripts():
    nodes = drawn(ZOO)
    assert nodes["blk:pctl"]["mark"]["math"] == ["msub", ["mi", "K"], ["mi", "p"]]
    e = nodes["blk:dl"]["mark"]["math"]
    assert e[0] == "msup" and e[1] == ["mi", "e"]
    integral = nodes["blk:util-half-adapt"]["mark"]
    assert integral["linear"] and integral["text"] == "K_iz/(z − 1)" and integral["alt_text"] == "K_i/s"


def _no_strings(t) -> bool:
    """A maths tree whose text never encodes structure as a string (no caret, no underscore, no Unicode sub- or
    superscript glyphs, no combining hat)."""
    if isinstance(t, str):
        return not any(c in t for c in "^_̂ₚᵢₖ₀⁻¹") or t == "^"
    if isinstance(t, dict):
        return True
    return all(_no_strings(k) for k in t[1:]) if t and t[0] != "mover" else _no_strings(t[1])


@pytest.mark.parametrize("model", [ZOO, RESIDENT, AWS])
def test_no_mark_encodes_maths_as_a_string(model):
    for n in drawn(model).values():
        if n.get("mark") and n["mark"]["math"] is not None:
            assert _no_strings(n["mark"]["math"]), (n["id"], n["mark"]["math"])


def test_a_resident_is_f_of_x_with_its_reset():
    m = drawn(RESIDENT)["blk:integrator"]["mark"]
    assert (m["key"], m["source"], m["text"]) == ("resident", "structural", "f(x, ·)")
    assert m["reset"] == {"x0": True}
    assert "handoff" in m["said"] and "memory" not in m["said"].split(":")[0]
    side = drawn(RESIDENT)["blk:integrator"]
    assert any("x" in str(x) and "g" in str(x) for x in side["math"])          # x⁺ = g(x, w) in the side panel


STEPPER = """
name: stepper
agents: {claude: {kind: ai, model: sonnet}}
stocks:
  queue: {unit: items, sensor: {manual: true}}
  workers: {unit: workers, sensor: {manual: true}}
flows:
  arrivals: {to: queue}
  served: {from: queue}
  hires: {to: workers, two-way: true}
goals:
  queue-short: {stock: queue, hold: "<= 10"}
blocks:
  staffer: {type: ai, agent: claude, prompt: "staff", in: goal.queue-short, every: 10m, out: flow.hires%s}
"""


def test_an_agent_stepping_a_setting_by_its_error_is_an_accumulator_not_c_of_z(tmp_path):
    m = drawn(spec_of(tmp_path, STEPPER % ""))["blk:staffer"]["mark"]
    assert (m["key"], m["source"], m["text"]) == ("accumulate", "structural", "Σf(e_k)")
    assert not m["linear"]                                             # its step is its own: no sign, no K_i


def test_with_gain_declared_it_is_k_i_z_over_z_minus_1(tmp_path):
    (tmp_path / "g").mkdir()
    m = drawn(spec_of(tmp_path / "g", STEPPER % ", gain: 2"))["blk:staffer"]["mark"]
    assert (m["key"], m["source"], m["linear"]) == ("integral", "declared", True)


def test_a_decision_and_a_judge_and_an_external_with_no_law(tmp_path):
    spec = spec_of(tmp_path, """
name: rungs
agents: {pick: {kind: decision}}
stocks:
  q: {unit: items, sensor: {manual: true}}
  r: {unit: pods, sensor: {manual: true}}
auxiliaries:
  u: {sensor: {manual: true}}
flows:
  a: {to: q}
  b: {from: q}
  s: {to: r, two-way: true}
goals:
  q-low: {stock: q, hold: "<= 3"}
blocks:
  chooser: {type: program, agent: pick, run: "true", goal: q-low, out: flow.b}
  outside: {type: external, out: flow.s, identify: {input: auxiliary.u, output: stock.r}}
""")
    nodes = drawn(spec)
    assert nodes["blk:chooser"]["mark"]["key"] == "decision"
    assert M.text(nodes["blk:chooser"]["mark"]["math"]) == "f̂(·) ∈ {k}"
    ext = nodes["blk:outside"]["mark"]
    assert (ext["key"], ext["above"], ext["source"]) == ("external", "not identified", "structural")


def test_an_identified_law_is_drawn_identified_with_its_time():
    spec = read(ZOO)[0]
    law = {"family": "onoff", "params": {}, "said": "on above 0.6", "short": "relay", "at": 1796380000.0}
    m = drawn(spec, {"laws": {"hpa": law}})["blk:hpa"]["mark"]
    assert (m["key"], m["source"]) == ("relay", "identified")
    assert m["above"].startswith("identified ")


def test_an_identified_law_does_not_revert_when_a_window_has_no_fit(monkeypatch):
    from ergostat.numbers import external as ex
    spec = read(ZOO)[0]
    p = types.SimpleNamespace(dir="/nowhere/zoo-flap")
    law = types.SimpleNamespace(as_dict=lambda: {"family": "ratio", "params": {}, "said": "ratio", "short": "ratio"})
    windows = iter([{"hpa": {"law": law}}, None, {"hpa": {"law": None}}, None])
    monkeypatch.setattr(ex, "cached", lambda p, spec, now=None: next(windows))
    first = ex.held(p, spec)
    assert first["hpa"]["family"] == "ratio"
    for _ in range(3):                                   # not fitted yet, no fit in a window, not fitted yet
        again = ex.held(p, spec)
        assert again["hpa"] == first["hpa"]               # kept, with the time it was fitted
    m = drawn(spec, {"laws": again})["blk:hpa"]["mark"]
    assert (m["key"], m["source"]) == ("saturation", "identified")


@pytest.mark.parametrize("model", [ZOO, RESIDENT])
def test_the_row_and_the_system_view_draw_the_same_mark(model):
    spec = read(model)[0]
    nodes = drawn(spec)
    rows = marks_of(spec, {})
    for name in spec.blocks:
        n = nodes.get(f"blk:{name}")
        if n is not None:
            assert rows[name] == n["mark"], name


def test_the_rows_carry_the_marks_and_the_function_word():
    from ergostat import model as mdl
    from ergostat.modelquery.control import loop_rows
    from ergostat.store import Project
    p = Project(mdl.load(RESIDENT.parent))
    a = types.SimpleNamespace(spec=p.model.spec, snap={}, p=p)
    g = types.SimpleNamespace(nodes={})
    row = next(r for r in loop_rows(a, g, None, "all") if r["goal"] == "ready-merged")
    blocks = [row["controller"], *row["chain"]] if row["controller"] else row["chain"]
    integ = next(b for b in blocks if b["block"] == "integrator")
    assert integ["mark"]["key"] == "resident" and integ["word"] == "integrate"
    assert row["process"]["mark"]["key"] == "stock"


@pytest.mark.parametrize("name, word", [("classifier", "classifier"), ("hiring", "hiring"), ("integrator", "integrate"),
                                        ("scaler", "scale"), ("router", "route"), ("writer", "write"), ("drafter", "draft")])
def test_verb_never_cuts_a_word(name, word):
    assert verb(name) == word
