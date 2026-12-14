"""Ergostat leaves none of its temporary folders behind (ergostat/tempdirs.py): a judge's trial, a materialization's draft,
a drafted program, a parity session's empty folder each remove theirs when done; what is left by a process killed
before its cleanup is swept a day later."""

from __future__ import annotations

import gc
import os
import tempfile
import time

from ergostat import tempdirs


def ours(d):
    return sorted(x for x in os.listdir(d) if x.startswith("ergostat-"))


def isolated(tmp_path, monkeypatch):
    d = tmp_path / "systmp"
    d.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(d))
    return d


def test_a_materialization_draft_s_record_is_removed_when_the_process_ends(tmp_path, monkeypatch):
    from ergostat.spec import trying
    from tests.test_materialization_try import GADGET, project
    d = isolated(tmp_path, monkeypatch)
    p = project(tmp_path)
    r = trying.run(p, "gadget", GADGET)
    assert trying.scratch(p, r["draft"]) is not None
    assert [x for x in ours(d) if x.startswith("ergostat-draft-")]
    trying._forget_all()                                  # (what atexit runs)
    assert ours(d) == []


def test_a_drafted_program_s_folder_goes_with_its_runner(tmp_path, monkeypatch):
    from ergostat.ladder.draft import program
    d = isolated(tmp_path, monkeypatch)
    decide = program.runner("print('{}')\n")
    assert len(ours(d)) == 1
    del decide
    gc.collect()
    assert ours(d) == []


def test_a_parity_session_s_empty_folder_goes_with_it(tmp_path, monkeypatch):
    from ergostat.bench import parity
    d = isolated(tmp_path, monkeypatch)
    c = parity.Claude()
    assert ours(d) == [c.empty.name]
    del c
    gc.collect()
    assert ours(d) == []


def test_a_judge_s_trial_leaves_no_folder(tmp_path, monkeypatch):
    from ergostat.bench import judging
    d = isolated(tmp_path, monkeypatch)
    judging.trial("judge-queue", 1, "value", "better")
    assert ours(d) == []


def test_what_a_killed_process_left_is_swept_a_day_later(tmp_path):
    old, new, other = tmp_path / "ergostat-try-old", tmp_path / "ergostat-try-new", tmp_path / "someone-else-old"
    for x in (old, new, other):
        (x / "home").mkdir(parents=True)
    day_ago = time.time() - 2 * tempdirs.OLD
    for x in (old, other):
        os.utime(x / "home", (day_ago, day_ago))
        os.utime(x, (day_ago, day_ago))
    link = tmp_path / "ergostat-judge-link"
    link.symlink_to(other)
    assert tempdirs.sweep(root=tmp_path) == ["ergostat-try-old"]
    assert not old.exists() and new.exists() and other.exists() and link.is_symlink()
