"""The smallest edit to a YAML file, made on its text so every comment, blank line and key order
stays as it was: a value changed on its own line, a key put into a map, entries added to a section.
An edit is a list of hunks; each says the lines it expects to find, so a file changed since the edit
was proposed is never written over blindly."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..oldwords import KEYS


class EditError(Exception):
    pass


def own(where, what: str) -> None:
    """A part a template made is written nowhere of its own: its instance's use: line stands for it. Changing it is
    changing the instance's with: (or the template), which the owner does, so an edit to it is refused."""
    if getattr(where, "remote", None):                # a remote's part (SPEC §4c): it runs there, and changes only there
        raise EditError(f"{what} belongs to remote {where.remote} ({where.url}), which runs it: a change to it is "
                        f"proposed to that ergostat's owner, as text, never written here")
    if getattr(where, "made_by", None):              # a goal type's part (spec/goaltypes.py): derived, never written
        raise EditError(f"{what} is made by {where.made_by}, at {where.file.name}:{where.line}: change that goal's "
                        f"section instead")
    if getattr(where, "template", None):
        raise EditError(f"{what} is made by template {where.template} (use {where.instance}, at {where.file.name}:"
                        f"{where.line}): change the instance's with:, or the template, instead")


@dataclass
class Hunk:
    line: int                    # 1-based: where the old lines start (for an insertion, the line it goes before)
    old: list[str] = field(default_factory=list)
    new: list[str] = field(default_factory=list)


@dataclass
class Edit:
    file: str
    hunks: list[Hunk]

    def as_dict(self) -> dict:
        return {"file": self.file, "hunks": [asdict(h) for h in self.hunks], "diff": self.diff()}

    @staticmethod
    def from_dict(d: dict) -> Edit:
        return Edit(d["file"], [Hunk(**h) for h in d["hunks"]])

    def diff(self) -> str:
        """As a reviewer reads it: each hunk's line, then what goes (−) and what comes (+)."""
        out = []
        for h in self.hunks:
            out.append(f"@@ {Path(self.file).name}:{h.line}")
            out += [f"- {x}" for x in h.old] + [f"+ {x}" for x in h.new]
        return "\n".join(out)


def number(v: float) -> str:
    """A value as YAML reads it back as the same float: four significant figures, never an exponent
    (YAML 1.1 readers take 1e-05 for a string)."""
    if v == 0:
        return "0"
    r = float(f"{v:.4g}")
    if r == int(r) and abs(r) < 1e15:
        return str(int(r))
    text = f"{r:.12f}".rstrip("0").rstrip(".")
    return text if float(text) == r else repr(r)


def duration(hours: float) -> str:
    """Hours written back as a duration, in the unit that reads best: 12.4s, 7.5m, 2.25h."""
    secs = hours * 3600.0
    for unit, size in (("d", 86400.0), ("h", 3600.0), ("m", 60.0), ("s", 1.0)):
        if secs >= size or unit == "s":
            return f"{number(secs / size)}{unit}"
    return f"{number(secs)}s"


def lines_of(path: Path) -> list[str]:
    """A file's lines: from the texts a change is being tried on (``spec.load.texts``, a scratch copy in memory) when
    it is one of them, else from the disk."""
    from ..spec.load import TEXTS
    over = TEXTS.get()
    if over:
        got = over.get(Path(path).resolve())
        if got is not None:
            return got.split("\n")
    return path.read_text(encoding="utf-8").split("\n")


SCALAR = r"(?P<v>\"[^\"]*\"|'[^']*'|[^\s,}#][^,}#]*?)"


def set_value(path: Path, line: int, key: str, value: str) -> Edit:
    """``key: <old>`` on that line becomes ``key: value``, whatever else the line holds (a comment
    after it, a map written on one line)."""
    ls = lines_of(path)
    if not 1 <= line <= len(ls):
        raise EditError(f"{path.name}:{line}: no such line")
    old = ls[line - 1]
    m = re.search(rf"(?<![\w-]){re.escape(key)}\s*:\s*{SCALAR}(?=\s*(?:[,}}]|#|$))", old)
    if m is None:
        raise EditError(f"{path.name}:{line}: {key}: is not on this line ({old.strip()})")
    new = old[:m.start("v")] + value + old[m.end("v"):]
    return Edit(str(path), [Hunk(line, [old], [new])])


def indent(s: str) -> int:
    return len(s) - len(s.lstrip(" "))


def _blank(s: str) -> bool:
    t = s.strip()
    return not t or t.startswith("#")


def add_key(path: Path, name_line: int, key: str, value: str) -> Edit:
    """``key: value`` put into the map whose name is on ``name_line`` (``alerts-fired:``), as its last
    key, at its keys' indentation (two more than the name when it has none)."""
    ls = lines_of(path)
    head = ls[name_line - 1]
    if re.search(r":\s*\{", head):
        raise EditError(f"{path.name}:{name_line}: the map is written on one line ({{...}}); write it out a key a line first")
    base = indent(head)
    end, child = name_line, None
    for i in range(name_line, len(ls)):
        s = ls[i]
        if _blank(s):
            continue
        if indent(s) <= base:
            break
        child = indent(s) if child is None else child
        end = i + 1
    at = end + 1
    pad = " " * (child if child is not None else base + 2)
    return Edit(str(path), [Hunk(at, [], [f"{pad}{key}: {value}"])])


def add_entries(path: Path, section: str, entries: list[list[str]]) -> Edit:
    """Entries (each its lines, indented as children of the section) added at the end of a
    top-level section, or a new section at the end of the file."""
    ls = lines_of(path)
    start = next((i for i, s in enumerate(ls) if opens(s) == section), None)
    if start is None:
        at = len(ls) if ls and ls[-1] == "" else len(ls) + 1      # before the newline the file ends with
        before = [""] if any(x.strip() for x in ls) else []
        return Edit(str(path), [Hunk(at, [], before + [f"{section}:"] + [x for e in entries for x in e])])
    end, child = start + 1, None
    for i in range(start + 1, len(ls)):
        s = ls[i]
        if _blank(s):
            continue
        if indent(s) == 0:
            break
        child = indent(s) if child is None else child
        end = i + 1
    shift = (child or 2) - 2
    body = [(" " * shift + x) if x.strip() else x for e in entries for x in e]
    return Edit(str(path), [Hunk(end + 1, [], body)])


_HEADER = re.compile(r"^([A-Za-z_][\w-]*)\s*:\s*(#.*)?$")


def opens(line: str) -> str | None:
    """The top-level section this line opens (``projections:``, the old word, opens ``materializations:``), or None."""
    m = _HEADER.match(line)
    return KEYS.get(m.group(1), m.group(1)) if m else None


def placed(edit: Edit) -> Edit:
    """The edit with each new top-level section it adds that the file now has (an earlier change wrote it since this
    one was made) added to that section instead: its entries at the section's end, never a second ``goals:``."""
    path = Path(edit.file)
    try:
        ls = lines_of(path)
    except OSError:
        return edit
    have = {x for s in ls if (x := opens(s))}
    hunks: list[Hunk] = []
    for h in edit.hunks:
        heads = [i for i, s in enumerate(h.new) if (m := _HEADER.match(s)) and m.group(1) in have]
        if h.old or not heads:
            hunks.append(_at_a_boundary(h, ls))
            continue
        keep, i, moved = [], 0, []
        while i < len(h.new):
            m = _HEADER.match(h.new[i])
            if i in heads:
                j = i + 1
                while j < len(h.new) and not _HEADER.match(h.new[j]):
                    j += 1
                body = h.new[i + 1:j]
                while body and not body[-1].strip():
                    body = body[:-1]
                while keep and not keep[-1].strip():      # the blank line that led into the section goes with it
                    keep = keep[:-1]
                if body:
                    moved.append(add_entries(path, m.group(1), [body]).hunks[0])
                i = j
                continue
            keep.append(h.new[i])
            i += 1
        for a in moved:
            if a.line == h.line:                          # the section is the file's last: its entries go first
                keep, a = a.new + keep, None
            if a is not None:
                hunks.append(a)
        if any(x.strip() for x in keep):
            hunks.append(Hunk(h.line, [], keep))
    return Edit(edit.file, hunks)


def _at_a_boundary(h: Hunk, ls: list[str]) -> Hunk:
    """A new top-level section put in where the file now has a section's body (lines were written above it since:
    a materialization healed, an entry added) moved to the file's end, never into the middle of another section. An
    insertion with no section of its own, or one replacing lines (each checked as it is applied), is left as it is."""
    first = next((x for x in h.new if x.strip()), "")
    i = h.line - 1
    if h.old or not _HEADER.match(first) or i >= len(ls):
        return h
    at = ls[i]
    if _HEADER.match(at) or at.startswith("#") or (not at.strip() and (i + 1 >= len(ls) or not ls[i + 1][:1].isspace())):
        return h
    return Hunk(len(ls) + 1, [], h.new)


def merge(edits: list[Edit]) -> Edit:
    files = {e.file for e in edits}
    if len(files) != 1:
        raise EditError("one file at a time")
    return Edit(edits[0].file, [h for e in edits for h in e.hunks])


def coalesced(edit: Edit) -> Edit:
    """Lines put in at a line another hunk of the same edit replaces from (a key added at the end of one entry, the
    next entry taken away) made one hunk: what is put in, then the replacement, so the two never clash
    (``apply_together``). Two hunks replacing from one line are left as they are (they clash)."""
    at: dict[int, list[Hunk]] = {}
    for h in edit.hunks:
        at.setdefault(h.line, []).append(h)
    out = []
    for line, hs in at.items():
        repl = [h for h in hs if h.old]
        if len(repl) == 1 and len(hs) > 1:
            out.append(Hunk(line, list(repl[0].old), [x for h in hs if not h.old for x in h.new] + list(repl[0].new)))
        else:
            out += hs
    return Edit(edit.file, out)


def apply(edit: Edit) -> str:
    """The file's new text, every hunk checked against what is there now; the last hunks first, so
    each line number still means what it meant."""
    path = Path(edit.file)
    ls = lines_of(path)
    for h in sorted(edit.hunks, key=lambda h: h.line, reverse=True):
        i = h.line - 1
        if ls[i:i + len(h.old)] != h.old:
            raise EditError(f"{path.name}:{h.line} has changed since this was proposed; ask for proposals again")
        ls[i:i + len(h.old)] = h.new
    return "\n".join(ls)


# ---- a map's keys as a whole: written, replaced or taken away; an entry taken away; edits applied together

def name_line(path: Path, line: int, name: str) -> int:
    """The line naming a map (``queue:``) at or above ``line`` (where its first key is, or the name itself)."""
    ls = lines_of(path)
    for i in range(min(line, len(ls)) - 1, -1, -1):
        if re.match(rf"^\s*{re.escape(name)}\s*:\s*(#.*)?$", ls[i]):
            return i + 1
        if re.match(rf"^\s*{re.escape(name)}\s*:\s*\{{", ls[i]):
            raise EditError(f"{path.name}:{i + 1}: {name} is written on one line ({{...}}); write it out a key a line first")
    raise EditError(f"{path.name}: {name}: not found above line {line}")


def children(ls: list[str], at: int) -> tuple[int, int | None]:
    """The last line (1-based) of what is under the line ``at``, and the indentation of its children."""
    base = indent(ls[at - 1])
    end, child = at, None
    for i in range(at, len(ls)):
        s = ls[i]
        if _blank(s):
            continue
        if indent(s) < base or (indent(s) == base and not s.lstrip().startswith("- ")):
            break               # (a block list may sit at its key's own indentation)
        child = indent(s) if child is None else child
        end = i + 1
    return end, child


def key_line(ls: list[str], at: int, key: str) -> int | None:
    end, child = children(ls, at)
    for i in range(at, end):
        if indent(ls[i]) == child and re.match(rf"^\s*{re.escape(key)}\s*:", ls[i]):
            return i + 1
    return None


def set_key(path: Path, at: int, key: str, value: str | list[str]) -> Edit:
    """``key: value`` in the map named on line ``at``, replacing the key and all under it when it is there,
    else added as its last key. A list of lines is written under ``key:``, one level in."""
    ls = lines_of(path)
    end, child = children(ls, at)
    pad = " " * (child if child is not None else indent(ls[at - 1]) + 2)
    body = [f"{pad}{key}: {value}"] if isinstance(value, str) else [f"{pad}{key}:"] + [f"{pad}  {x}" for x in value]
    k = key_line(ls, at, key)
    if k is None:
        return Edit(str(path), [Hunk(end + 1, [], body)])
    kend, _ = children(ls, k)
    return Edit(str(path), [Hunk(k, ls[k - 1:kend], body)])


def remove_key(path: Path, at: int, key: str) -> Edit | None:
    ls = lines_of(path)
    k = key_line(ls, at, key)
    if k is None:
        return None
    kend, _ = children(ls, k)
    return Edit(str(path), [Hunk(k, ls[k - 1:kend], [])])


def remove_entry(path: Path, at: int) -> Edit:
    """The entry named on line ``at`` and everything under it, taken away."""
    ls = lines_of(path)
    end, _ = children(ls, at)
    return Edit(str(path), [Hunk(at, ls[at - 1:end], [])])


def overlaps(a: Hunk, b: Hunk) -> bool:
    """Two hunks that touch the same lines (an insertion at the line another replaces counts)."""
    a0, a1 = a.line, a.line + max(len(a.old), 1)
    b0, b1 = b.line, b.line + max(len(b.old), 1)
    if not a.old and not b.old:
        return False                            # two insertions at one place both go in, in order
    return a0 < b1 and b0 < a1


def _opens_section(h: Hunk) -> bool:
    """A hunk that only inserts lines starting with a new top-level section (``goals:``)."""
    first = next((x for x in h.new if x.strip()), "")
    return not h.old and bool(_HEADER.match(first))


def apply_together(edits: list[Edit], text: dict[str, str] | None = None) -> dict[str, str]:
    """Every edit's hunks applied to their files at once, in memory (each file's text, from ``text`` or the
    disk): the files' new texts. Hunks that touch the same lines refuse (``EditError``)."""
    by: dict[str, list[Hunk]] = {}
    for e in edits:
        by.setdefault(e.file, []).extend(e.hunks)
    out = {}
    for f, hunks in by.items():
        ls = (text or {}).get(f, None)
        ls = ls.split("\n") if ls is not None else lines_of(Path(f))
        for i, a in enumerate(hunks):
            for b in hunks[i + 1:]:
                if a is not b and overlaps(a, b):
                    raise EditError(f"{Path(f).name}:{a.line} is changed by two of them")
        # (hunks inserting at one line, as entries added to the file's last section and a new section after it are:
        #  the new section's go in first, so they end up after the entries that continue the section above them)
        for h in sorted(hunks, key=lambda h: (h.line, _opens_section(h)), reverse=True):
            i = h.line - 1
            if ls[i:i + len(h.old)] != h.old:
                raise EditError(f"{Path(f).name}:{h.line} has changed since this was proposed; ask for proposals again")
            ls[i:i + len(h.old)] = h.new
        out[f] = "\n".join(ls)
    return out


def unified(old: str, new: str, name: str) -> str:
    """The change as a unified diff, three lines of context: what Accept writes."""
    import difflib
    return "".join(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                        f"a/{name}", f"b/{name}", n=3))


# ---- a value written so YAML reads it back as given

PLAIN = re.compile(r"^[A-Za-z0-9(+-][^:#'\"{}\[\],&*!|>%@`]*$")
YAML11 = re.compile(r"^(?:y|n|yes|no|on|off|true|false|null|~|[-+]?[0-9_.:]+(?:e[-+]?[0-9]+)?)$", re.I)


def scalar(v) -> str:
    """A value as a YAML scalar: a number or a boolean as itself, plain text when it reads back as the same text
    (YAML 1.1 and 1.2 alike), else double-quoted (a JSON string is a YAML one)."""
    import json
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int | float):
        return number(float(v)) if isinstance(v, float) else str(v)
    t = str(v).replace("\n", " ").strip()
    if PLAIN.match(t) and not YAML11.match(t) and not t.endswith(" ") and ": " not in t and " #" not in t:
        return t
    return json.dumps(t, ensure_ascii=False)


def set_inline(path: Path, line: int, key: str, value: str) -> Edit:
    """``key: value`` put into a map written on one line (``sensor: {run: x, every: 2s}``), or set there."""
    ls = lines_of(path)
    old = ls[line - 1]
    m = re.search(r"\{(.*)\}\s*(#.*)?$", old)
    if m is None or "{" in m.group(1):
        raise EditError(f"{path.name}:{line}: not a map written on one line")
    body = m.group(1)
    hit = re.search(rf"(?:^|,)\s*{re.escape(key)}\s*:\s*{SCALAR}\s*(?=,|$)", body)
    if hit:
        new_body = body[:hit.start("v")] + value + body[hit.end("v"):]
    else:
        new_body = body.rstrip() + f", {key}: {value}"
    new = old[:m.start(1)] + new_body + old[m.end(1):]
    return Edit(str(path), [Hunk(line, [old], [new])])
