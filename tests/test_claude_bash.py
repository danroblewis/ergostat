"""The files a Bash command reads and changes, read as file objects (ergostat/claude_bash.py, claude_objects.py;
docs/CLAUDE-CODE-LOOP.md), on made-up commands and made-up sessions only (no real session's words), no AI."""

import importlib.util
import os
from pathlib import Path

import pytest

from ergostat import claude_bash as cb
from ergostat import claude_mine as cm
from ergostat import claude_objects as co

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "claude-code-loop"
_spec = importlib.util.spec_from_file_location("ccb_transcript", EXAMPLE / "sim" / "transcript.py")
transcript = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(transcript)

CWD = "/home/owner/project"
HOME = os.path.expanduser("~")


def ops(cmd: str, cwd: str = CWD) -> list[tuple]:
    """(what, path, how) of each file op, paths relative to cwd where inside it."""
    out = []
    for what, p, how, _, to, _ in cb.files(cmd, cwd).ops:
        rel = os.path.relpath(p, cwd) if p.startswith(cwd + "/") else p
        out.append((what, rel, how) + ((os.path.relpath(to, cwd),) if to else ()))
    return out


def unknown(cmd: str, cwd: str = CWD) -> list[tuple]:
    return cb.files(cmd, cwd).unknown


@pytest.mark.parametrize("cmd, want", [
    ("cat src/a.py", [("read", "src/a.py", "cat")]),
    ("head -n 40 src/a.py", [("read", "src/a.py", "head")]),
    ("head -20 a.py b.py", [("read", "a.py", "head"), ("read", "b.py", "head")]),
    ("tail -n +5 notes.md", [("read", "notes.md", "tail")]),
    ("less a.py", [("read", "a.py", "less")]),
    ("wc -l a.py", [("read", "a.py", "wc")]),
    ("grep -n 'def main' src/a.py src/b.py", [("read", "src/a.py", "grep"), ("read", "src/b.py", "grep")]),
    ("grep -e one -e two a.py", [("read", "a.py", "grep")]),
    ("grep -A 3 -m1 x a.py", [("read", "a.py", "grep")]),
    ("rg -n 'x' src/a.py", [("read", "src/a.py", "rg")]),
    ("sed -n '10,40p' src/a.py", [("read", "src/a.py", "sed -n")]),
    ("sed 's/a/b/' a.py", [("read", "a.py", "sed")]),
    ("sed -i '' 's/old/new/' src/a.py", [("edit", "src/a.py", "sed -i")]),
    ("sed -i 's/old/new/' src/a.py", [("edit", "src/a.py", "sed -i")]),
    ("sed -i.bak -e 's/a/b/' x.c y.c", [("edit", "x.c", "sed -i"), ("edit", "y.c", "sed -i")]),
    ("sed -E -i '' -e 's/a/b/' x.c", [("edit", "x.c", "sed -i")]),
    ("perl -pi -e 's/a/b/g' lib/a.pl", [("edit", "lib/a.pl", "perl -i")]),
    ("perl -i -pe 's/a/b/' a.txt", [("edit", "a.txt", "perl -i")]),
    ("perl -ne 'print if /x/' a.txt", [("read", "a.txt", "perl")]),
    ("perl tool.pl a.txt", []),
    ("echo one > out.md", [("edit", "out.md", ">")]),
    ("echo two >> notes.md", [("edit", "notes.md", ">>")]),
    ("make &> build.log", [("edit", "build.log", "&>")]),
    ("python3 run.py 2>&1 >/dev/null", []),
    ("python3 run.py 2> err.txt", [("edit", "err.txt", ">")]),
    ("sort < in.txt", [("read", "in.txt", "<")]),
    ("ls | tee -a list.md", [("edit", "list.md", "tee")]),
    ("cat > src/new.py <<'EOF'\nimport os\nprint($HOME)\nEOF", [("edit", "src/new.py", "heredoc")]),
    ("cat <<EOF > b.py\nx = 1\nEOF", [("edit", "b.py", "heredoc")]),
    ("tee c.py <<'EOF' >/dev/null\nx = 1\nEOF", [("edit", "c.py", "tee")]),
    ("cp a.py b.py", [("read", "a.py", "cp"), ("edit", "b.py", "cp")]),
    ("cp a.py lib/", [("read", "a.py", "cp"), ("edit", "lib/a.py", "cp")]),
    ("cp a.py b.py lib", [("read", "a.py", "cp"), ("edit", "lib/a.py", "cp"), ("read", "b.py", "cp"),
                          ("edit", "lib/b.py", "cp")]),
    ("mv old.py new.py", [("edit", "new.py", "mv"), ("move", "old.py", "mv", "new.py")]),
    ("mv a.py pkg/", [("edit", "pkg/a.py", "mv"), ("move", "a.py", "mv", "pkg/a.py")]),
    ("rm -f a.py b.py", [("remove", "a.py", "rm"), ("remove", "b.py", "rm")]),
    ("rm -rf build/out.js", [("remove", "build/out.js", "rm")]),
    ("git checkout -- a.py", [("restore", "a.py", "git checkout")]),
    ("git checkout HEAD~2 -- a.py", [("edit", "a.py", "git checkout")]),
    ("git restore a.py b.py", [("restore", "a.py", "git restore"), ("restore", "b.py", "git restore")]),
    ("git restore --staged a.py", []),
    ("git restore --source=HEAD~1 a.py", [("edit", "a.py", "git restore")]),
    ("git -C sub restore x.py", [("restore", "sub/x.py", "git restore")]),
    ("git mv a.py b.py", [("edit", "b.py", "git mv"), ("move", "a.py", "git mv", "b.py")]),
    ("git rm a.py", [("remove", "a.py", "git rm")]),
    ("git rm --cached a.py", []),
    ("git add a.py && git commit -m 'x'", []),
    ("python3 - <<'EOF'\nfrom pathlib import Path\ntext = open('in.txt').read()\n"
     "open('out.json', 'w').write(text)\nPath('p.cfg').write_text('x')\nEOF",
     [("read", "in.txt", "python"), ("edit", "out.json", "python"), ("edit", "p.cfg", "python")]),
    ("uv run python -c \"open('c.txt', 'a').write('x')\"", [("edit", "c.txt", "python")]),
    ("python3 script.py data.csv", []),
    ("bash -c 'sed -i s/a/b/ q.py'", [("edit", "q.py", "sed -i")]),
    ("sudo -n cat /etc/hosts.conf", [("read", "/etc/hosts.conf", "cat")]),
    ("A=1 B=2 cat a.py", [("read", "a.py", "cat")]),
])
def test_each_command_form_says_its_files(cmd, want):
    got = ops(cmd)
    assert sorted(got) == sorted(want), cmd


def test_pipes_chains_subshells_and_substitutions():
    got = ops("cd sub && cat a.py | grep -n x b.py; (cd /elsewhere && rm c.py); cat d.py && x=$(head e.py) "
              "|| wc `echo` f.py")
    assert sorted(got) == sorted([("read", "sub/a.py", "cat"), ("read", "sub/b.py", "grep"),
                                  ("remove", "/elsewhere/c.py", "rm"), ("read", "sub/d.py", "cat"),
                                  ("read", "sub/e.py", "head"), ("read", "sub/f.py", "wc")])
    assert ops("cd /abs/dir; cat rel.py") == [("read", "/abs/dir/rel.py", "cat")]
    assert ops("cd ~ && cat .zshrc.bak") == [("read", HOME + "/.zshrc.bak", "cat")]
    assert ops("for f in a b; do cat c.py; done") == [("read", "c.py", "cat")]
    assert ops("cat a.py # cat b.py") == [("read", "a.py", "cat")]
    assert ops("cat 'with space.py' \"q.py\" esc\\ aped.py") == [
        ("read", "with space.py", "cat"), ("read", "q.py", "cat"), ("read", "esc aped.py", "cat")]


def test_a_path_from_a_variable_a_glob_or_a_lost_cwd_is_unknown_never_guessed():
    assert ops("cat $F \"$DIR/a.py\" ${X}.py *.py src/[ab].py {a,b}.py") == []
    assert sorted(w for w, _ in unknown("cat $F \"$DIR/a.py\" ${X}.py *.py src/[ab].py {a,b}.py")) == [
        "glob", "glob", "glob", "variable", "variable", "variable"]
    assert ops("cd $WT && sed -i 's/a/b/' a.py") == [] and unknown("cd $WT && sed -i 's/a/b/' a.py") == [
        ("cwd", "sed -i")]
    assert ops("cd - && cat a.py") == [] and ops("cd \"$(git rev-parse --show-toplevel)\" && cat a.py") == []
    assert ops("cat a.py", cwd="") == [] and unknown("cat a.py", cwd="") == [("cwd", "cat")]
    assert ops("echo x > \"$OUT\"") == [] and unknown("echo x > \"$OUT\"") == [("variable", ">")]
    for cmd in ("grep -rn x src", "rg x lib", "rm -rf build", "cp -r a b", "mv dist old", "cp a.py backup",
                "git checkout -- .", "git restore src/"):
        assert ops(cmd) == [] or all(w == "read" for w, *_ in ops(cmd)), cmd
        assert ("directory?" in [w for w, _ in unknown(cmd)]), cmd
    py = "python3 - <<EOF\nopen(name, 'w')\nopen('$HOME/x.txt', 'w')\nopen('lit.txt', mode)\nEOF"
    assert ops(py) == [] and sorted(w for w, _ in unknown(py)) == ["expression", "expression", "expression"]
    assert unknown("python3 - <<'EOF'\nthis is not python(\nEOF") == [("not python", "python")]


# --- the objects: made-up sessions ----------------------------------------------------------------------------------

def labelled(script, by_use: bool = False):
    st = co.fresh()
    if by_use:
        st["by_use"] = {}
    news = []
    for _, line in script.lines:
        co.label(line, st)
        news += st["news"]
        st["news"] = []
    return st, news


def moves(news, path):
    return [e for e, i, _ in news if i == f"file/{{owner}}/{path}"]


def test_a_session_that_reads_edits_verifies_and_commits_through_bash_alone_holds_its_files():
    s = transcript.Script("ba5h0001-0000-0000-0000-000000000000").prompt("fix the parser")
    s.bash("sed -n '1,80p' src/parser.py | head -40 && grep -n split src/util.py", "(lines)")
    s.bash("sed -i '' 's/split(\",\")/split_quoted()/' src/parser.py", "")
    s.bash("cat > tests/test_parser_quotes.py <<'EOF'\ndef test_q():\n    assert True\nEOF", "")
    s.bash("uv run pytest -q tests/test_parser_quotes.py", "1 passed in 0.10s")
    s.bash('git add src/parser.py tests/test_parser_quotes.py && git commit -m "parser: quoted fields"',
           "[main 9c8b7a6] parser: quoted fields\n 2 files changed")
    st, news = labelled(s.say("done"), by_use=True)
    assert moves(news, "src/parser.py") == ["file.read", "file.edited", "file.verified", "file.committed"]
    assert moves(news, "tests/test_parser_quotes.py") == ["file.edited", "file.verified", "file.committed"]
    assert moves(news, "src/util.py") == ["file.read"]
    edited = [d for e, i, d in news if e == "file.edited"]
    assert {d["how"] for d in edited} == {"sed -i", "heredoc"} and {d["tool"] for d in edited} == {"Bash"}
    assert co.outcome(st) == "committed" and st["phase"] == "done"
    p = co.compress([d["phase"] for e, _, d in news if e == "process.moved"])
    assert p == ["orient", "edit", "verify", "commit", "done"]
    # each object event is kept by the call that made it (the chat margin and chatlink find them by its id)
    sed_id = next(i for i, evs in st["by_use"].items() if any(e == "file.edited" and d.get("how") == "sed -i"
                                                               for e, _, d in evs))
    assert sed_id.startswith("toolu_")
    assert [e for e, _, _ in st["by_use"][sed_id] if e.startswith("file.")] == ["file.edited"]


def test_an_edit_before_a_failing_check_in_one_line_is_failing_and_a_failed_line_without_a_check_did_nothing():
    s = transcript.Script("ba5h0002-0000-0000-0000-000000000000").prompt("go")
    s.bash("sed -i 's/a/b/' src/a.py && uv run pytest -q", "1 failed, 3 passed", code=1)
    s.bash("cat src/missing.py", "cat: src/missing.py: No such file or directory", code=1)
    s.bash("sed -i 's/x/y/' src/c.py", "sed: can't read", code=2)
    s.bash("uv run pytest -q && echo ok > status.md", "1 failed", code=1)
    st, news = labelled(s)
    assert moves(news, "src/a.py") == ["file.edited", "file.failed"]
    assert moves(news, "src/missing.py") == [] and moves(news, "src/c.py") == [] and moves(news, "status.md") == []
    assert co.open_now(st)["unverified"] == ["src/a.py"]


def test_scratch_files_and_logs_are_objects_but_owe_no_check_and_a_restore_undoes_an_edit():
    s = transcript.Script("ba5h0003-0000-0000-0000-000000000000").prompt("look")
    s.bash("cat > /tmp/probe.py <<'EOF'\nprint(1)\nEOF\npython3 /tmp/probe.py", "1")
    s.bash("uv run python tool.py > run.log 2>&1", "")
    s.bash("sed -i 's/a/b/' src/a.py", "")
    s.bash("git checkout -- src/a.py", "")
    st, news = labelled(s.say("nothing to change"))
    assert moves(news, "/tmp/probe.py") == ["file.edited"] and moves(news, "run.log") == ["file.edited"]
    assert moves(news, "src/a.py") == ["file.edited", "file.restored"]
    assert co.open_now(st) == {"unverified": [], "failing": [], "todos": [], "uncommitted": []}
    assert st["phase"] == "done" and co.outcome(st) == "no-edits"
    assert co.kind_of("Bash", {"command": "cat > /tmp/probe.py <<'EOF'\nx\nEOF"}, CWD) == "run"   # as before
    assert co.kind_of("Bash", {"command": "sed -i 's/a/b/' src/a.py"}, CWD) == "edit"


def test_a_worktree_the_command_cds_into_is_the_work_and_paths_follow_the_line_cwd():
    s = transcript.Script("ba5h0004-0000-0000-0000-000000000000").prompt("in a worktree")
    s.bash("cd /work/wt && sed -i 's/a/b/' src/a.py && rm -f old.py && mv b.py lib/b.py", "")
    s.cwd = CWD + "/sub"                         # Claude Code's shell moved: the transcript says so
    s.bash("cat inner.py", "x")
    st, news = labelled(s.say("left for review"))
    assert moves(news, "/work/wt/src/a.py") == ["file.edited"]
    assert moves(news, "/work/wt/old.py") == ["file.removed"]
    assert moves(news, "/work/wt/b.py") == ["file.moved"]
    assert [d["to"] for e, _, d in news if e == "file.moved"] == ["/work/wt/lib/b.py"]
    assert moves(news, "sub/inner.py") == ["file.read"]
    assert co.open_now(st)["unverified"] == ["/work/wt/src/a.py", "/work/wt/lib/b.py"]
    assert st["phase"] == "gave-up"


def test_the_miner_reads_bash_edits_as_edits_and_keeps_no_text(tmp_path):
    root = tmp_path / "projects" / "demo"
    root.mkdir(parents=True)
    s = transcript.Script("ba5h0005-0000-0000-0000-000000000000").prompt("change it")
    s.bash("grep -n thing src/m.py", "(match)").bash("sed -i 's/a/b/' src/m.py", "")
    s.bash("uv run pytest -q", "3 passed").say("done")
    import json
    (root / f"{s.sid}.jsonl").write_text("".join(json.dumps(line) + "\n" for _, line in s.lines))
    eps = cm.episodes(root / f"{s.sid}.jsonl")
    assert [e["phases"] for e in eps] == [["orient", "edit", "verify", "done"]]
    assert eps[0]["edits"] == 1 and eps[0]["outcome"] == "verified"
    out = tmp_path / "m.json"
    assert cm.main(["--root", str(root), "--json", str(out)]) == 0
    assert "src/m.py" not in out.read_text() and "sed" not in out.read_text()
