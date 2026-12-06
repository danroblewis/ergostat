"""The files a Bash command reads and changes, where the command says so plainly (claude_objects.py reads them as
file objects; docs/CLAUDE-CODE-LOOP.md).

Claude Code reads and changes most files through Bash (``cat``, ``sed -n``, ``grep``, ``sed -i``, a heredoc into a
file, ``cp``, ``git restore``...), not through Read and Edit. ``files(cmd, cwd)`` reads one command line with a small
shell tokenizer (the standard library's ``shlex`` knows no heredocs, redirections or ``$(...)``, so this is its own,
of the same few rules: quotes, backslashes, operators, redirections, heredocs, ``$(...)`` and backticks, comments)
and says, for each simple command in its pipes, chains (``&&``, ``||``, ``;``), subshells and substitutions, which
files it reads and which it edits, removes or moves.

**Never a guess.** A path built from a variable (``$X``, ``$(...)``), a glob (``*``, ``?``, ``[...]``, ``{a,b}``),
a relative path after a ``cd`` to somewhere not literal, a name with no suffix (``src``, ``build/``) where a directory may be meant (a recursive
``grep -r``, ``rg``, ``rm -r``; ``cp``, ``mv``, ``git restore``), and a
Python ``open`` of anything but a literal, is not resolved: it is reported as unknown, with why. Relative paths are
resolved against the cwd the transcript records for the call, and any literal ``cd`` before them in the line.

The commands read: ``cat``, ``head``, ``tail``, ``less``, ``more``, ``wc``, ``grep``/``egrep``/``fgrep``/``rg``
(their file arguments), ``sed`` (without ``-i``), ``perl`` (without ``-i``), ``< f``. Edited: ``sed -i``,
``perl -i``, ``> f``, ``>> f``, ``&> f``, ``tee f``, a heredoc into a file, ``cp`` (the destination; the source
read), ``mv`` and ``git mv`` (the destination; the source moved), ``git checkout <commit> -- f``,
``git restore --source <commit> f``, and a
Python program given inline (``python - <<EOF``, ``python -c``) that opens a literal path (``open('f', 'w')``,
``Path('f').write_text``). Removed: ``rm``, ``git rm``. Restored to what was committed (its edits undone):
``git checkout -- f``, ``git restore f``. ``sh -c``/``bash -c`` with a literal command, and the
prefixes ``sudo``, ``env``, ``time``, ``nohup``, ``command``, ``exec``, ``timeout N``, ``uv run`` are read through.
"""

from __future__ import annotations

import ast
import os
import re
import warnings

OPS = ("&&", "||", ";;", "|&", ";", "|", "&", "(", ")")
REDIRS = ("&>>", "&>", "<<<", "<<-", "<<", "<>", "<&", ">>", ">|", ">&", "<", ">")
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
SUFFIX = re.compile(r"[^/.][^/]*\.[A-Za-z0-9_]+$")        # a basename with a suffix: a file, never a directory


class _W:
    """A word: its text after quote removal, and whether the shell would change it (a variable or substitution,
    ``dyn``; a glob or brace, ``glob``)."""
    __slots__ = ("text", "dyn", "glob", "quoted")

    def __init__(self):
        self.text, self.dyn, self.glob, self.quoted = "", False, False, False


def _close(s: str, i: int, open_: str, close: str) -> int:
    """The index just past the ``close`` matching an ``open_`` before ``i`` (quotes respected), or len(s)."""
    depth, n = 1, len(s)
    while i < n:
        c = s[i]
        if c == "\\":
            i += 2
            continue
        if c == "'":
            j = s.find("'", i + 1)
            i = n if j < 0 else j + 1
            continue
        if c == '"':
            i += 1
            while i < n and s[i] != '"':
                i += 2 if s[i] == "\\" else 1
            i += 1
            continue
        if c == open_:
            depth += 1
        elif c == close:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


def tokens(s: str) -> list:
    """A command line's tokens: ``["w", _W]``, ``["op", op]`` (a newline is ``"\\n"``), ``["r", op, fd, body,
    delimiter, quoted]`` (a redirection, its target the next word; a heredoc's body is its text, its delimiter is
    consumed here, and ``quoted`` says the shell does not expand the body), and ``["s", text]``, a command
    substitution (``$(...)``, backticks) inside the command it is in, as its own command line."""
    out: list = []
    subs = out                             # a substitution goes into the stream where it is met
    heredocs: list = []                    # redirection tokens whose bodies start at the next newline
    w: _W | None = None
    i, n = 0, len(s)

    def end():
        nonlocal w
        if w is not None:
            out.append(["w", w])
            w = None

    def word() -> _W:
        nonlocal w
        if w is None:
            w = _W()
        return w

    while i < n:
        c = s[i]
        if c == "\\" and i + 1 < n:
            if s[i + 1] == "\n":
                i += 2
                continue
            word().text += s[i + 1]
            w.quoted = True
            i += 2
            continue
        if c in " \t\r":
            end()
            i += 1
            continue
        if c == "\n":
            end()
            out.append(["op", "\n"])
            i += 1
            for h in heredocs:             # each heredoc's body, in order, up to its delimiter's line
                delim, strip = h[4], h[1] == "<<-"
                lines = []
                while i < n:
                    j = s.find("\n", i)
                    line = s[i:] if j < 0 else s[i:j]
                    i = n if j < 0 else j + 1
                    if (line.lstrip("\t") if strip else line) == delim:
                        break
                    lines.append(line)
                h[3] = "\n".join(lines)
            heredocs = []
            continue
        if c == "#" and w is None:
            j = s.find("\n", i)
            i = n if j < 0 else j
            continue
        if c == "'":
            j = s.find("'", i + 1)
            j = n if j < 0 else j
            word().text += s[i + 1:j]
            w.quoted = True
            i = j + 1
            continue
        if c == '"':
            ww = word()
            ww.quoted = True
            i += 1
            while i < n and s[i] != '"':
                if s[i] == "\\" and i + 1 < n and s[i + 1] in '"\\$`\n':
                    ww.text += s[i + 1] if s[i + 1] != "\n" else ""
                    i += 2
                elif s[i] in "$`":
                    i = _dollar(s, i, ww, subs)
                else:
                    ww.text += s[i]
                    i += 1
            i += 1
            continue
        if c in "$`":
            i = _dollar(s, i, word(), subs)
            continue
        op = next((o for o in REDIRS if s.startswith(o, i)), None)
        if op:
            fd = ""
            if w is not None and w.text.isdigit() and not w.quoted and not w.dyn and op[0] in "<>":
                fd, w = w.text, None
            end()
            tok = ["r", op, fd, None, "", False]
            out.append(tok)
            i += len(op)
            if op in ("<<", "<<-"):        # its delimiter: the next word, quotes removed
                while i < n and s[i] in " \t":
                    i += 1
                j = i
                while j < n and s[j] not in " \t\n;&|<>()":
                    j += 1
                raw = s[i:j]
                tok[4] = raw.replace("'", "").replace('"', "").replace("\\", "")
                tok[5] = raw != tok[4]             # a quoted delimiter: the body is not expanded
                heredocs.append(tok)
                i = j
            continue
        op = next((o for o in OPS if s.startswith(o, i)), None)
        if op:
            end()
            out.append(["op", op])
            i += len(op)
            continue
        ww = word()
        if c in "*?[":
            ww.glob = True
        elif c == "{" and "," in s[i:_close(s, i + 1, "{", "}")]:
            ww.glob = True
        elif c == "~" and not ww.text:
            j = i + 1
            if j < n and s[j] not in "/ \t\n;&|<>)":
                ww.dyn = True              # ~user
            ww.text += os.path.expanduser("~")
            i += 1
            continue
        ww.text += c
        i += 1
    end()
    return out


def _dollar(s: str, i: int, w: _W, subs: list) -> int:
    """A ``$...`` or backtick at ``i``: the word is dynamic; a command substitution's text is kept to read too."""
    w.dyn = True
    if s[i] == "`":
        j = s.find("`", i + 1)
        j = len(s) if j < 0 else j
        subs.append(["s", s[i + 1:j]])
        return j + 1
    if s.startswith("$((", i):
        return _close(s, i + 3, "(", ")") + 1
    if s.startswith("$(", i):
        j = _close(s, i + 2, "(", ")")
        subs.append(["s", s[i + 2:j - 1]])
        return j
    if s.startswith("${", i):
        return _close(s, i + 2, "{", "}")
    if s.startswith("$'", i):
        j = s.find("'", i + 2)
        return len(s) if j < 0 else j + 1
    j = i + 1
    if j < len(s) and (s[j].isdigit() or s[j] in "?#@*!$-"):
        return j + 1
    while j < len(s) and (s[j].isalnum() or s[j] == "_"):
        j += 1
    if j == i + 1:
        w.dyn = False                      # a lone $
        w.text += "$"
    return j


# --- the simple commands, and what each does to which file -------------------------------------------------------

class Found:
    """What one command line does to files: ``ops`` as ``(what, path, how, segment, extra, cwd)`` with ``what`` one
    of ``read``, ``edit``, ``remove``, ``move`` (``extra`` is a move's destination), ``path`` absolute, and ``cwd``
    the folder the command ran in; ``unknown``
    as ``(why, how)``; ``segments``, each simple command's words, in order."""

    def __init__(self):
        self.ops: list[tuple] = []
        self.unknown: list[tuple[str, str]] = []
        self.segments: list[str] = []


def files(cmd: str, cwd: str) -> Found:
    """The files one Bash command line reads, edits, removes or moves, resolved against ``cwd`` (module docstring)."""
    f = Found()
    _line(str(cmd or ""), cwd or None, f, 0)
    return f


def _line(cmd: str, cwd: str | None, f: Found, depth: int) -> None:
    if depth > 4:
        return
    toks = tokens(cmd)
    stack: list[str | None] = []
    seg: list = []
    for t in toks + [["op", ";"]]:
        if t[0] != "op":
            seg.append(t)
            continue
        if seg:
            cwd = _simple(seg, cwd, f, depth)
            seg = []
        if t[1] == "(":
            stack.append(cwd)
        elif t[1] == ")" and stack:
            cwd = stack.pop()


def _resolve(w: _W, cwd: str | None, how: str, f: Found) -> str | None:
    """A word as an absolute path, or None (and why, in ``f.unknown``) when it is not literal."""
    if w.dyn:
        f.unknown.append(("variable", how))
        return None
    if w.glob:
        f.unknown.append(("glob", how))
        return None
    p = w.text
    if not p or p == "-" or p.startswith("/dev/"):
        return None
    if not os.path.isabs(p):
        if cwd is None:
            f.unknown.append(("cwd", how))
            return None
        p = os.path.join(cwd, p)
    return os.path.normpath(p)


def _opts(words: list[_W], valued: str = "", long_valued: tuple = ()) -> tuple[set[str], dict[str, str], list[_W]]:
    """A command's arguments read: its flags (short, each letter; long, ``--name``), its options' values, and its
    operands. A short option in ``valued`` takes a value (the rest of its cluster, or the next word)."""
    flags: set[str] = set()
    vals: dict[str, str] = {}
    rest: list[_W] = []
    i, done = 0, False
    while i < len(words):
        w = words[i]
        t = w.text
        i += 1
        if done or w.dyn or not t.startswith("-") or t == "-":
            rest.append(w)
            continue
        if t == "--":
            done = True
            continue
        if t.startswith("--"):
            name, eq, v = t.partition("=")
            flags.add(name)
            if eq:
                vals[name] = v
            elif name in long_valued and i < len(words):
                vals[name] = words[i].text
                i += 1
            continue
        for k, c in enumerate(t[1:], 1):
            flags.add(c)
            if c in valued:
                v = t[k + 1:]
                if not v and i < len(words):
                    v = words[i].text
                    i += 1
                vals.setdefault(c, v)
                break
    return flags, vals, rest


KEYWORDS = {"{", "}", "!", "if", "then", "else", "elif", "do", "while", "until"}
UV_VALUED = {"--with", "--python", "--project", "--directory", "--package", "--extra", "--group", "--env-file",
             "--index", "--index-url", "--with-requirements", "--with-editable"}
PREFIX = {"sudo", "time", "nohup", "command", "exec", "builtin", "nice"}
READS = {"cat", "head", "tail", "less", "more", "wc"}
PYTHON = re.compile(r"^python(?:3(?:\.\d+)?)?$")


def _simple(seg: list, cwd: str | None, f: Found, depth: int) -> str | None:
    """One simple command (its words and redirections): its files into ``f``; returns the cwd after it."""
    words: list[_W] = []
    redirs: list = []
    k = 0
    for t in seg:                          # $(...) and `...`: commands too, run first, in a subshell
        if t[0] == "s":
            _line(t[1], cwd, f, depth + 1)
    seg = [t for t in seg if t[0] != "s"]
    while k < len(seg):
        t = seg[k]
        if t[0] == "r":
            target = None
            if t[1] not in ("<<", "<<-") and k + 1 < len(seg) and seg[k + 1][0] == "w":
                target = seg[k + 1][1]
            redirs.append((t, target))
            k += 1 if target is None else 2
        else:
            words.append(t[1])
            k += 1
    while words and NAME.match(words[0].text) and not words[0].quoted:   # A=b cmd
        words.pop(0)
    while words:                                                         # sudo cmd, env A=b cmd, uv run cmd ...
        w0 = os.path.basename(words[0].text)
        if words[0].text in KEYWORDS and not words[0].quoted:
            words = words[1:]
        elif w0 in PREFIX:
            words = [x for x in words[1:]]
            while words and words[0].text.startswith("-"):
                words.pop(0)
        elif w0 == "env":
            words = words[1:]
            while words and (words[0].text.startswith("-") or NAME.match(words[0].text)):
                words.pop(0)
        elif w0 == "timeout":
            words = words[1:]
            while words and words[0].text.startswith("-"):
                words.pop(0)
            words = words[1:]
        elif w0 == "uv" and len(words) > 1 and words[1].text == "run":
            words = words[2:]                    # uv run's own options, up to its command
            while words and words[0].text.startswith("-"):
                t = words.pop(0).text
                if (t in UV_VALUED or t == "-p") and words:
                    words.pop(0)
        else:
            break
    f.segments.append(" ".join(w.text for w in words))
    n = len(f.segments) - 1
    name = os.path.basename(words[0].text) if words and not words[0].dyn else ""
    args = words[1:]
    heredoc = next((t for t, _ in redirs if t[1] in ("<<", "<<-")), None)

    def op(what, w, how, extra=None):
        p = _resolve(w, cwd, how, f) if isinstance(w, _W) else w
        if p:
            f.ops.append((what, p, how, n, extra, cwd))
        return p

    for t, target in redirs:                     # > f, >> f, &> f, < f
        if target is None or t[1] in ("<<", "<<-", "<<<"):
            continue
        if t[1] in (">&", "<&") and (target.text.isdigit() or target.text == "-"):
            continue
        if t[1] == "<":
            op("read", target, "<")
        else:
            how = "heredoc" if heredoc and name in ("cat", "") else t[1].replace("|", "")
            op("edit", target, how)

    if not name:
        return cwd
    if name in ("cd", "pushd"):
        if not args:
            return os.path.expanduser("~")
        w = args[0]
        if w.dyn or w.glob or w.text == "-":
            return None
        p = w.text if os.path.isabs(w.text) else (os.path.join(cwd, w.text) if cwd else None)
        return os.path.normpath(p) if p else None
    if name in READS:
        _, _, rest = _opts(args, "nc" if name in ("head", "tail") else "", ("--lines", "--bytes"))
        for w in rest:
            op("read", w, name)
    elif name in ("grep", "egrep", "fgrep", "rg"):
        rg = name == "rg"
        flags, vals, rest = _opts(args, "efgtTmABCMjEr" if rg else "efmABCdD",
                                  ("--regexp", "--file", "--glob", "--iglob", "--type", "--type-not", "--max-count",
                                   "--context", "--after-context", "--before-context", "--replace", "--max-depth",
                                   "--include", "--exclude", "--exclude-dir", "--label", "--threads", "--sort",
                                   "--sortr", "--encoding", "--pre", "--pre-glob", "--max-filesize", "--engine"))
        if not ({"e", "f", "--regexp", "--file"} & flags):
            rest = rest[1:]                      # the pattern
        deep = rg or bool({"r", "R", "--recursive", "--dereference-recursive"} & flags)
        for w in rest:
            _maybe_dir(w, deep, cwd, f, op, "read", name)
    elif name in ("sed", "gsed"):
        flags, vals, rest = _opts(args, "efl", ("--expression", "--file", "--line-length"))
        inplace = "--in-place" in flags or any(_sed_i(w.text) for w in args)
        if inplace and any(w.text == "-i" for w in args):             # BSD: sed -i '' (its suffix: '' or .bak)
            k = next(j for j, w in enumerate(args) if w.text == "-i")
            if k + 1 < len(args) and (args[k + 1].text == "" or re.match(r"^\.[\w.-]*$", args[k + 1].text)) \
                    and args[k + 1] in rest:
                rest = [w for w in rest if w is not args[k + 1]]
        if not ({"e", "f", "--expression", "--file"} & flags):
            rest = rest[1:]                      # the script
        how = "sed -i" if inplace else ("sed -n" if "n" in flags else "sed")
        for w in rest:
            op("edit" if inplace else "read", w, how)
    elif name == "perl":
        inplace, script, rest, i = False, False, [], 0
        while i < len(args):
            t = args[i].text
            i += 1
            if t.startswith("-") and len(t) > 1 and not script and not rest:
                for k, c in enumerate(t[1:], 1):
                    if c == "i":
                        inplace = True
                        break                    # the rest of the cluster is its backup suffix
                    if c in "eE":
                        script = True
                        if not t[k + 1:]:
                            i += 1
                        break
                    if c in "MIl0x":
                        break
                continue
            rest.append(args[i - 1])
        if not script:
            return cwd                           # perl prog.pl ...: a program run
        for w in rest:
            op("edit" if inplace else "read", w, "perl -i" if inplace else "perl")
    elif name == "tee":
        for w in _opts(args)[2]:
            op("edit", w, "tee")
    elif name in ("cp", "mv") or (name == "git" and _git(args)[0] == "mv"):
        how = name if name != "git" else "git mv"
        a = args if name != "git" else _git(args)[1]
        flags, vals, rest = _opts(a, "tS", ("--target-directory", "--suffix"))
        if {"t", "--target-directory"} & flags:
            f.unknown.append(("directory?", how))
            return cwd
        if name == "cp" and {"r", "R", "a", "--recursive", "--archive"} & flags:
            f.unknown.append(("directory?", how))
            return cwd
        if len(rest) < 2:
            return cwd
        srcs, dst = rest[:-1], rest[-1]
        base = _resolve(dst, cwd, how, f)
        if not base:
            return cwd
        many = len(srcs) > 1 or dst.text.endswith("/") or dst.text in (".", "..")
        for s in srcs:
            sp = _resolve(s, cwd, how, f)
            if not sp:
                continue
            if s.text.endswith("/") or not SUFFIX.search(os.path.basename(sp)):
                f.unknown.append(("directory?", how))   # a source with no suffix may be a directory: not guessed
                continue
            if many:
                to = os.path.join(base, os.path.basename(sp))
            elif SUFFIX.search(os.path.basename(base)):
                to = base
            else:
                f.unknown.append(("directory?", how))
                to = None                        # a destination with no suffix may be a directory: not guessed
            if how == "cp":
                op("read", sp, how)
                if to:
                    op("edit", to, how)
            else:
                if to:
                    op("edit", to, how)
                op("move", sp, how, to)
    elif name == "rm" or (name == "git" and _git(args)[0] == "rm"):
        how = "rm" if name == "rm" else "git rm"
        flags, _, rest = _opts(args if name == "rm" else _git(args)[1])
        if "--cached" in flags:
            return cwd
        deep = bool({"r", "R", "--recursive"} & flags)
        for w in rest:
            _maybe_dir(w, deep, cwd, f, op, "remove", how)
    elif name == "git":
        sub, rest, base = _git(args, cwd)
        paths, what = [], "restore"                # from the index or HEAD: back to what was committed
        if sub == "checkout" and any(w.text == "--" for w in rest):
            k = next(j for j, w in enumerate(rest) if w.text == "--")
            paths, how = rest[k + 1:], "git checkout"
            if any(not w.text.startswith("-") for w in rest[:k]):
                what = "edit"                      # git checkout <commit> -- f: another version
        elif sub == "restore":
            flags, _, paths = _opts(rest, "s", ("--source",))
            how = "git restore"
            if ({"S", "--staged"} & flags) and not ({"W", "--worktree"} & flags):
                return cwd
            if {"s", "--source"} & flags:
                what = "edit"
        for w in paths:
            if w.text.endswith("/") or w.text in (".", "..") or (
                    not w.dyn and not w.glob and not SUFFIX.search(os.path.basename(w.text))):
                f.unknown.append(("directory?", how))
                continue
            op(what, _resolve(w, base, how, f), how)
    elif PYTHON.match(name):
        flags, vals, rest = _opts(args, "cmWX")
        code, literal = None, True
        if "c" in vals:
            if any(w.dyn for w in args):
                f.unknown.append(("variable", "python"))
                return cwd
            code = vals["c"]
        elif "m" not in vals and (not rest or rest[0].text == "-") and heredoc and heredoc[3] is not None:
            code = heredoc[3]
            literal = heredoc[5]
        if code is not None:
            _python(code, literal, cwd, f, op)
    elif name in ("sh", "bash", "zsh"):
        flags, vals, rest = _opts(args)
        if "c" in flags and rest and not rest[0].dyn:
            _line(rest[0].text, cwd, f, depth + 1)
    return cwd


def _sed_i(t: str) -> bool:
    """A sed option cluster that says in place (``-i``, ``-i.bak``, ``-Ei``; not ``-e`` 's value)."""
    if not t.startswith("-") or t.startswith("--"):
        return False
    for c in t[1:]:
        if c == "i":
            return True
        if c in "efl":
            return False
    return False


def _git(args: list[_W], cwd: str | None = None) -> tuple[str, list[_W], str | None]:
    """git's subcommand, its arguments, and the folder its paths are relative to (``-C dir``)."""
    base, i = cwd, 0
    while i < len(args):
        t = args[i].text
        if t == "-C" and i + 1 < len(args):
            w = args[i + 1]
            base = None if (w.dyn or w.glob or base is None and not os.path.isabs(w.text)) else \
                os.path.normpath(os.path.join(base or "", w.text))
            i += 2
        elif t in ("-c", "--git-dir", "--work-tree", "--namespace") and i + 1 < len(args):
            i += 2
        elif t.startswith("-"):
            i += 1
        else:
            return t, args[i + 1:], base
    return "", [], base


def _maybe_dir(w: _W, deep: bool, cwd, f: Found, op, what: str, how: str) -> None:
    """A path that may be a directory (a recursive search or removal): a file only when its name has a suffix."""
    if deep and not w.dyn and not w.glob and (w.text.endswith("/") or not SUFFIX.search(os.path.basename(w.text))):
        f.unknown.append(("directory?", how))
        return
    op(what, w, how)


def _python(code: str, literal: bool, cwd: str | None, f: Found, op) -> None:
    """A Python program given inline: each ``open``, ``Path(...).write_text`` ... of a literal path (when the shell
    expands the program, only a literal with no ``$`` in it)."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")        # (an invalid escape in its strings: not ours to say)
            tree = ast.parse(code)
    except (SyntaxError, ValueError):
        f.unknown.append(("not python", "python"))
        return
    moved = any(isinstance(n, ast.Attribute) and n.attr == "chdir" for n in ast.walk(tree))

    def lit(node) -> str | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if not literal and ("$" in node.value or "`" in node.value):
                return None
            return node.value
        return None

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        path, what = None, None
        if isinstance(fn, ast.Name) and fn.id == "open" and node.args:
            path = node.args[0]
            mode = node.args[1] if len(node.args) > 1 else next(
                (k.value for k in node.keywords if k.arg == "mode"), None)
            m = lit(mode) if mode is not None else "r"
            what = None if m is None else ("edit" if set(m) & set("wax+") else "read")
        elif isinstance(fn, ast.Attribute) and fn.attr in ("write_text", "write_bytes", "read_text", "read_bytes") \
                and isinstance(fn.value, ast.Call) and fn.value.args and (
                (isinstance(fn.value.func, ast.Name) and fn.value.func.id == "Path")
                or (isinstance(fn.value.func, ast.Attribute) and fn.value.func.attr == "Path")):
            path = fn.value.args[0]
            what = "edit" if fn.attr.startswith("write") else "read"
        else:
            continue
        p = lit(path)
        if p is None or what is None:
            f.unknown.append(("expression", "python"))
            continue
        if p.startswith("~"):
            p = os.path.expanduser(p)
        if not os.path.isabs(p) and (moved or cwd is None):
            f.unknown.append(("cwd", "python"))
            continue
        op(what, os.path.normpath(os.path.join(cwd or "", p)), "python")
