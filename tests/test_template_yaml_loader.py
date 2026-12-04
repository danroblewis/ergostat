"""The built-in templates are parsed by libyaml's safe loader when PyYAML has it (a tenth of the time: every
``${lib}`` process and every model load reads them all), with the same YAML 1.2 booleans, so a parse is the same either
way; without libyaml, PyYAML's own loader reads them alike."""

from __future__ import annotations

import pytest
import yaml

from ergostat.library import templates as tp

BUILTIN = sorted(tp.HERE.glob("*/template.yaml"))


def test_every_builtin_template_parses_the_same_with_libyaml_and_without():
    if not getattr(yaml, "__with_libyaml__", False):
        pytest.skip("PyYAML built without libyaml here")
    assert issubclass(tp._Loader, yaml.CSafeLoader) and len(BUILTIN) >= 30
    for f in BUILTIN:
        text = f.read_text(encoding="utf-8")
        assert yaml.load(text, Loader=tp._Loader) == yaml.load(text, Loader=tp._PyLoader), f   # noqa: S506
    words = "a: yes\nb: no\nc: true\nd: False\ne: on\nf: 1.5\ng: 0x10\nh: ~\n"
    assert yaml.load(words, Loader=tp._Loader) == yaml.load(words, Loader=tp._PyLoader) == \
        {"a": "yes", "b": "no", "c": True, "d": False, "e": "on", "f": 1.5, "g": 16, "h": None}   # noqa: S506


def test_without_libyaml_the_templates_are_read_by_pyyamls_own_loader(monkeypatch):
    monkeypatch.setattr(yaml, "__with_libyaml__", False)
    monkeypatch.delattr(yaml, "CSafeLoader", raising=False)
    assert tp._fastest() is yaml.SafeLoader
    loader = tp._loader(tp._fastest())
    assert all(c.__module__ != "yaml.cyaml" for c in loader.__mro__)
    for f in BUILTIN:
        text = f.read_text(encoding="utf-8")
        assert yaml.load(text, Loader=loader) == yaml.load(text, Loader=tp._PyLoader), f   # noqa: S506
