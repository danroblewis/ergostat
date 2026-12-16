"""The model's own files are scanned and parsed by libyaml when PyYAML has it (spec/load.py ``_base``), else by
PyYAML's own parser: the nodes, their line marks and styles are the same either way, so what is read (each map's lines,
the YAML 1.1 findings, the duplicate keys) is too, over every example model, the test fixtures and the built-in
templates; YAML that is not valid is said in PyYAML's own words whichever reads it."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

import importlib

ld = importlib.import_module("ergostat.spec.load")

ROOT = Path(__file__).resolve().parent.parent
# (an example's data/ folder holds what its blocks downloaded, untracked: not ergostat's YAML)
FILES = sorted({*(f for f in ROOT.glob("examples/**/*.yaml") if "data" not in f.relative_to(ROOT / "examples").parts[1:]),
                *ROOT.glob("tests/**/*.yaml"), *ROOT.glob("ergostat/library/templates/*/template.yaml")})
C = pytest.mark.skipif(not getattr(yaml, "__with_libyaml__", False), reason="PyYAML built without libyaml here")


def _node(n):
    out = (type(n).__name__, n.tag, getattr(n, "style", None) or None, getattr(n, "flow_style", None),   # (plain: "" or None)
           n.start_mark.line, n.start_mark.column, n.end_mark.line, n.end_mark.column)
    if isinstance(n, yaml.MappingNode):
        return out + tuple((_node(k), _node(v)) for k, v in n.value)
    if isinstance(n, yaml.SequenceNode):
        return out + tuple(_node(v) for v in n.value)
    return out + (n.value,)


def _plain(x):
    if isinstance(x, ld.Map):
        return ("map", str(x.where), {k: str(w) for k, w in x.lines.items()}, {k: _plain(v) for k, v in x.items()})
    if isinstance(x, list):
        return [_plain(v) for v in x]
    return x


@C
def test_the_nodes_marks_and_styles_are_the_same_with_libyaml():
    assert ld._base() is yaml.CSafeLoader and len(FILES) >= 50
    for f in FILES:
        text = f.read_text(encoding="utf-8")
        try:
            a = [_node(d) for d in yaml.compose_all(text, Loader=yaml.CSafeLoader)]
        except yaml.YAMLError as e:                  # (not YAML at all, as loops.yaml's prose: neither reads it)
            with pytest.raises(type(e)):
                list(yaml.compose_all(text, Loader=yaml.SafeLoader))
            continue
        b = [_node(d) for d in yaml.compose_all(text, Loader=yaml.SafeLoader)]
        assert a == b, f


@C
def test_what_is_read_and_found_is_the_same_with_libyaml():
    for f in FILES:
        text = f.read_text(encoding="utf-8")
        pa, pb = [], []
        try:
            a = yaml.load(text, Loader=ld._loader(f, pa, yaml.CSafeLoader))   # noqa: S506
            b = yaml.load(text, Loader=ld._loader(f, pb, yaml.SafeLoader))    # noqa: S506
        except yaml.YAMLError:                       # (several documents, or not YAML: the parse said alike above)
            continue
        assert _plain(a) == _plain(b), f
        assert [(p.level, p.message, str(p.where), p.code) for p in pa] == \
            [(p.level, p.message, str(p.where), p.code) for p in pb], f


def test_yaml_that_is_not_valid_is_said_alike(tmp_path):
    f = tmp_path / "ergostat.yaml"
    f.write_text("name: x\nstocks:\n  a: [1, 2\n  b: yes\n")
    got = []
    assert ld.read_file(f, got) is None
    pb = []
    try:
        yaml.load(f.read_text(), Loader=ld._loader(f, pb, yaml.SafeLoader))   # noqa: S506
    except yaml.YAMLError as e:
        want = f"not valid YAML: {getattr(e, 'problem', None) or e}"
    assert [p.message for p in got] == [want] and got[0].code == "yaml"


@C
def test_a_yaml_11_word_is_found_whichever_parser_reads_it(tmp_path):
    f = tmp_path / "ergostat.yaml"
    f.write_text("name: x\nstocks:\n  a: {unit: u, on: yes}\n")
    got = []
    ld.read_file(f, got)
    assert [p.code for p in got] == ["yaml-1.1"] and got[0].where.line == 3


def test_without_libyaml_pyyamls_own_parser_reads_the_model(monkeypatch, tmp_path):
    monkeypatch.setattr(yaml, "__with_libyaml__", False)
    assert ld._base() is yaml.SafeLoader
    f = tmp_path / "ergostat.yaml"
    f.write_text("name: x\nstocks:\n  a: {unit: u, on: yes}\n")
    got = []
    data = ld.read_file(f, got)
    assert data["stocks"]["a"]["on"] == "yes" and data["stocks"].at("a").line == 3
