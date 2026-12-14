"""A **display** change (``ergostat.model-change`` of kind display): one that changes dashboards (``dashboards:``, and a
materialization's own ``dashboards:``) and nothing else of the model, so no dynamics and no replay (SPEC §4f). ``save``
makes one from a dashboard edited where it is drawn and accepts it at once (the owner saving is the owner accepting):
the server works out the YAML entry from the dashboard (the person saving it never writes or sees YAML to edit) and
writes it where it belongs; ``reset`` takes a saved one out again; ``keep`` makes the same change and leaves it waiting
for an Accept. ``beside`` is the guard: a change is display only when every file it edits reads, dashboards left out,
as the same data as before."""

from __future__ import annotations

import dataclasses
import json
import re
import time
from pathlib import Path

import yaml

from . import proposals as pr
from . import trial as tr
from . import version as ver
from . import yamledit as ye

NAME = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
SIZES = ("s", "m", "l", "full")


DISPLAY = ("dashboards", "pages", "item_pages", "kind_pages")   # what the page shows alone: the dashboards, own pages,
#                                                  one item's own page, every item of a kind's (items:, kinds:)


def display_only(before, after) -> bool:
    """Whether ``dashboards:`` (or ``pages:``) changed and nothing else of the compiled model did (every other field,
    the words too)."""
    if all(ver._plain(getattr(before, k)) == ver._plain(getattr(after, k)) for k in DISPLAY):
        return False
    def plain(spec, name: str):
        v = ver._plain(getattr(spec, name))
        if name == "uses" and isinstance(v, dict):     # where a use is written (its line) moves with lines added above
            v = {k: {a: b for a, b in u.items() if a != "where"} if isinstance(u, dict) else u for k, u in v.items()}
        return v
    return ver.words(before) == ver.words(after) and all(
        plain(before, f.name) == plain(after, f.name) for f in dataclasses.fields(before) if f.name not in DISPLAY)


def beside(texts: dict[str, str]) -> list[str]:
    """What the new ``texts`` change besides ``dashboards:``: each file's top-level keys whose data differs (a file
    that cannot be read, before or after, counts as changed whole)."""
    out = []
    for f, new in texts.items():
        try:
            a = yaml.safe_load("\n".join(ye.lines_of(Path(f)))) or {}
            b = yaml.safe_load(new) or {}
        except (yaml.YAMLError, OSError):
            out.append(f"{Path(f).name}: it cannot be read")
            continue
        if not isinstance(a, dict) or not isinstance(b, dict):
            out.append(f"{Path(f).name}: not a map")
            continue
        a, b = _shown(a), _shown(b)
        out += [f"{Path(f).name}: {k}" for k in sorted(set(a) | set(b), key=str) if a.get(k) != b.get(k)]
    return out


def _shown(data: dict) -> dict:
    """A file's data without what is display only: ``dashboards:``, ``pages:``, and each materialization's own
    ``dashboards:``."""
    out = {k: v for k, v in data.items() if k not in DISPLAY}
    if isinstance(out.get("materializations"), dict):
        out["materializations"] = {n: {k: v for k, v in m.items() if k != "dashboards"} if isinstance(m, dict) else m
                              for n, m in out["materializations"].items()}
    return out


def _panel(x) -> dict:
    from ..spec.dashboards import KINDS, PANEL_KEYS, ROW_KEYS, kind_of
    if isinstance(x, dict) and "row" in x and "panel" not in x and "kind" not in x:     # a row of panels: its keys, its panels each
        if not isinstance(x.get("panels", []), list):
            raise pr.ProposalError("not kept: a row's panels are a list")
        return {**{k: v for k, v in x.items() if k in ROW_KEYS - {"panels"} and v not in (None, "", False)},
                "panels": [_panel(y) for y in x.get("panels", [])]}
    kind = kind_of(x) if isinstance(x, dict) else None
    if isinstance(x, dict) and kind in (None, "query") and isinstance(x.get("queries"), list):
        # (a draft an older page kept, a chart of queries: the component its chart family is now, spec/query_panel.py)
        from ..spec.query_panel import as_component
        x = as_component(x)
        kind = x["panel"]
    if kind in KINDS:                              # a kind of panel: its own keys, as dashboards: declares it
        size = x.get("size") if x.get("size") in SIZES else "m"
        out = {k: v for k, v in x.items() if k in (PANEL_KEYS | KINDS[kind]) - {"size"} and v not in (None, "")}
        return {**out, "size": size + ("-tall" if x.get("tall") is True else "")}
    raise pr.ProposalError("not kept: a panel is a map, {panel: KIND, ...}")


def _window(spec, v) -> str | None:
    """The window a dashboard opens with, as written (``7d``), from a draft's ``since``: its words, or seconds as the
    API answers it; None when there is none, or the record cannot hold it."""
    from ..durations import parse_duration
    if isinstance(v, int | float) and not isinstance(v, bool) and v > 0:
        v = next(f"{v / n:g}{u}" for n, u in ((86400, "d"), (3600, "h"), (60, "m"), (1, "s")) if v % n == 0 or n == 1)
    try:
        return v if isinstance(v, str) and parse_duration(v) <= spec.keep else None
    except (ValueError, OverflowError):
        return None                                   # a window the record cannot hold: the page's own, not kept


def entry(spec, draft, own: str | None = None) -> tuple[str, list[str]]:
    """The draft's name and its ``dashboards:`` entry, as lines (each panel one JSON line, which YAML reads as written).
    ``own``: a materialization's own dashboard of that role (``list``, ``show``), its entry named so, with no ``nav:`` or
    ``page:`` (drawn at the materialization's addresses) and its title only if it has one."""
    if not isinstance(draft, dict) or not isinstance(draft.get("panels"), list) or not draft["panels"]:
        raise pr.ProposalError("not kept: a draft is {title, panels: [...]}, with a panel at least")
    if draft.get("rows") or draft.get("vars"):
        raise pr.ProposalError("not kept: an old draft's rows and vars stay in the draft (dashboards: holds its "
                               "variables: and each panel's repeat:)")
    title = str(draft.get("title") or ("" if own or draft.get("page") else "Dashboard"))[:200]   # a page's: its thing's name
    name = own or str(draft.get("name") or re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "dashboard")[:64].strip("-")
    declared = name in (getattr(spec, "dashboards", None) or {})    # one already there: by its name (a system's: S.NAME)
    if not own and not declared and (not NAME.match(name) or name == "default"):
        raise pr.ProposalError(f"not kept: {name!r} is not a dashboard's name (lowercase letters, digits and -, "
                               "starting with a letter; not default)")
    body: dict = {"title": title} if title else {}
    if isinstance(draft.get("description"), str) and draft["description"].strip():
        body["description"] = draft["description"].strip()[:2000]
    for k in () if own else ("nav", "page"):          # in the navigation; in place of one of the page's own pages
        if draft.get(k) not in (None, "", False):
            body[k] = draft[k]
    if (window := _window(spec, draft.get("since"))) is not None:
        body["window"] = window
    if isinstance(draft.get("variables"), dict) and draft["variables"]:   # (checked as declared, once it is written)
        body["variables"] = draft["variables"]
    panels = [_panel(x) for x in draft["panels"]]
    lines = [f"  {name}:", *(f"    {k}: {json.dumps(v)}" for k, v in body.items()), "    panels:",
             *(f"      - {json.dumps(x, sort_keys=True)}" for x in panels)]
    if yaml.safe_load("\n".join(lines)) != {name: {**body, "panels": panels}}:
        raise pr.ProposalError("not kept: the draft does not read back as YAML the same")
    return name, lines


def _full(target: tuple) -> str:
    """A target's name: P.ROLE (a materialization's own), P.items.KEY (one item's own page), P.kinds.KIND (every item of a
    kind's page), pages.PAGE (the project's own
    page), else the dashboard's."""
    if target[0] in ("item", "kind"):
        return f"{target[1]}.{target[0]}s.{target[2]}"
    return f"{target[1]}.{target[2]}" if target[0] == "materialization" else f"pages.{target[1]}" if target[0] == "page" \
        else target[1]


def _key_line(key: str) -> str:
    """An item's key as a YAML key: as written when YAML reads it back as that string, else quoted (``"1"``)."""
    try:
        if re.match(r"^[A-Za-z0-9_][\w./@+-]*$", key) and yaml.safe_load(f"{key}: 0") == {key: 0}:
            return key
    except yaml.YAMLError:
        pass
    return json.dumps(key)


def target_of(spec, draft) -> tuple:
    """Where a dashboard is saved: ``("page", PAGE)`` for the project's own page of every system or thing (asked for as
    ``{level: project, page: PAGE}``: ``pages:`` in the main file), ``("materialization", P, ROLE)`` for a materialization's own
    list or show (asked for as ``{materialization: P, role: list|show}``, or by its name P.ROLE), else
    ``("dashboard", NAME)``."""
    from ..spec.dashboards import PAGE_KINDS, MATERIALIZATION_DASHBOARDS
    d = draft if isinstance(draft, dict) else {}
    if d.get("level") == "item":                       # one item's own page: under its materialization, by its key
        k, key = spec.items.get(str(d.get("materialization") or "")), d.get("item")
        if k is None or not isinstance(key, str) or not key.strip() or "\n" in key or \
                (getattr(k, "where", None) is None and not k.name.startswith("ergostat.")):
            raise pr.ProposalError("not kept: one item's own page is {level: item, materialization: P, item: KEY}, P a "
                                   "materialization of the model and KEY its item's key (/P/KEY)")
        return ("item", k.name, key)
    if d.get("level") == "kind":                       # every item of a kind's page: under its materialization, by the kind
        k, kind = spec.items.get(str(d.get("materialization") or "")), d.get("kind")
        if k is None or not isinstance(kind, str) or not kind.strip() or "/" in kind or "\n" in kind or \
                (getattr(k, "where", None) is None and not k.name.startswith("ergostat.")):
            raise pr.ProposalError("not kept: the page of every item of a kind is {level: kind, materialization: P, kind: "
                                   "KIND}, P a materialization of the model and KIND its items' keys' first part (/P/KIND/...)")
        return ("kind", k.name, kind)
    if d.get("level") is not None:
        if d.get("level") != "project" or d.get("page") not in PAGE_KINDS:
            raise pr.ProposalError(f"not kept: a page of the project's own is {{level: project, page: PAGE}}, PAGE one "
                                   f"of {', '.join(PAGE_KINDS)}")
        return ("page", d["page"])
    old = spec.dashboards.get(str(d.get("name") or ""))
    if old is not None and old.materialization:
        return ("materialization", old.materialization, old.role)
    if d.get("materialization") is not None or d.get("role") is not None:
        if d.get("role") not in MATERIALIZATION_DASHBOARDS or d.get("materialization") not in spec.items or \
                (getattr(spec.items[d["materialization"]], "where", None) is None and
                 not str(d["materialization"]).startswith("ergostat.")):
            raise pr.ProposalError(f"not kept: a materialization's own dashboard is {{materialization: P, role: "
                                   f"{' or '.join(MATERIALIZATION_DASHBOARDS)}}}, P a materialization of the model (a built-in's "
                                   "under pages: P:)")
        return ("materialization", d["materialization"], d["role"])
    return ("dashboard", None)


def _children(ls: list[str], at: int, lines: list[str]) -> list[str]:
    """An entry's lines (``entry``'s, its name first) put in place of the one named on line ``at``: its own name line
    kept as written (a system's file names it without the system), its keys at that line's children's indentation."""
    head = ls[at - 1]
    if re.search(r":\s*\{", head):
        raise ye.EditError(f"line {at}: the dashboard is written on one line ({{...}}); write it out a key a line first")
    pad = " " * ye.indent(head)
    return [head.split("#")[0].rstrip(), *(pad + x[2:] for x in lines[1:])]


def _materialization_line(spec, name: str) -> tuple[Path, int]:
    """The file a materialization is defined in, and the line naming it."""
    k = spec.items[name]
    ye.own(k.where, f"materialization {name}")
    f = Path(k.where.file)
    at = ye.name_line(f, k.where.line, name)
    if re.search(r":\s*\{", ye.lines_of(f)[at - 1]):
        raise ye.EditError(f"{f.name}:{at}: materialization {name} is written on one line ({{...}}); write it out a key a "
                           "line first")
    return f, at


def system_of(spec, draft) -> str:
    """The system a dashboard is saved for (``system:`` of the draft: the system whose address it is drawn at), ""
    the top level."""
    s = draft.get("system") if isinstance(draft, dict) else None
    if s in (None, ""):
        return ""
    from ..spec.scope import scope
    if not isinstance(s, str) or s not in scope(spec):
        raise pr.ProposalError(f"not kept: {s!r} is not a system of the model")
    return s


def _defaults_system(f: Path) -> str | None:
    try:
        data = yaml.safe_load("\n".join(ye.lines_of(f))) or {}
    except (yaml.YAMLError, OSError):
        return None
    d = data.get("defaults") if isinstance(data, dict) else None
    return d.get("system") if isinstance(d, dict) else None


def system_file(spec, system: str) -> Path | None:
    """The file a system's own things are written in (its ``defaults: system:`` is the system): where its dashboards
    are saved. None: the model has none, so a dashboard of it is written in the main file with ``system:``."""
    tables = (spec.dashboards, spec.stocks, spec.flows, spec.goals, spec.items, spec.blocks, spec.auxiliaries,
              spec.agents, spec.parameters)
    files = dict.fromkeys(Path(w.file) for t in tables for x in t.values()
                          if (w := getattr(x, "where", None)) is not None and getattr(w, "file", None))
    return next((f for f in files if _defaults_system(f) == system), None)


def _with_system(lines: list[str], system: str, f: Path) -> list[str]:
    """A system's dashboard entry, with ``system:`` when the file it is written in is not that system's own."""
    if not system or _defaults_system(f) == system:
        return lines
    return [lines[0], f"    system: {json.dumps(system)}", *lines[1:]]


def _edit(p, spec, target: tuple, lines: list[str], system: str = "") -> ye.Edit:
    """The entry added under ``dashboards:`` (or, a materialization's own, under the materialization's ``dashboards:`` in the
    file it is defined in; a system's, in the system's own file, else the main file with ``system:``), or put in
    place of the one declared there."""
    if target[0] == "materialization":
        _, name, role = target
        old = spec.dashboards.get(f"{name}.{role}")
        if old is not None and old.where is not None:
            f, at = Path(old.where.file), old.where.line
            ls = ye.lines_of(f)
            end, _ = ye.children(ls, at)
            return ye.Edit(str(f), [ye.Hunk(at, ls[at - 1:end], _children(ls, at, lines))])
        return _own_edit(p, spec, name, None, lines)    # role: then its keys
    if target[0] in ("item", "kind"):                 # one item's own page, every item of a kind's: under its materialization
        return _item_edit(p, spec, target, lines)
    if target[0] == "page":                           # the project's own page: pages: in the main file
        old = spec.pages.get(target[1])
        if old is None or old.where is None:
            return ye.add_entries(Path(p.model.path), "pages", [lines])
        f, at = Path(old.where.file), old.where.line
        ls = ye.lines_of(f)
        end, _ = ye.children(ls, at)
        return ye.Edit(str(f), [ye.Hunk(at, ls[at - 1:end], _children(ls, at, lines))])
    full = target[1] or lines[0].strip().rstrip(":")
    old = spec.dashboards.get(full)
    if old is None or old.where is None:
        f = (system_file(spec, system) if system else None) or Path(p.model.path)
        return ye.add_entries(f, "dashboards", [_with_system(lines, system, f)])
    f, at = Path(old.where.file), old.where.line
    ls = ye.lines_of(f)
    end, _ = ye.children(ls, at)
    return ye.Edit(str(f), [ye.Hunk(at, ls[at - 1:end], _children(ls, at, _with_system(lines, old.system or "", f)))])


def _item_edit(p, spec, target: tuple, lines: list[str]) -> ye.Edit:
    """One item's own page (``item``), or every item of a kind's (``kind``), put in place of the one there, else added
    under its materialization's ``dashboards: items:`` (``kinds:``; a declared materialization, in the file it is defined in), or
    under ``pages: P: items:`` (``kinds:``) in the main file (a built-in's, which no file defines), each holder made
    when it is not there."""
    level, name, key = target
    old = (spec.item_pages if level == "item" else spec.kind_pages).get(name, {}).get(key)
    if old is not None and old.where is not None:
        f, at = Path(old.where.file), old.where.line
        ls = ye.lines_of(f)
        end, _ = ye.children(ls, at)
        return ye.Edit(str(f), [ye.Hunk(at, ls[at - 1:end], _children(ls, at, lines))])
    return _own_edit(p, spec, name, f"{level}s", lines)


def _own_edit(p, spec, name: str, holder: str | None, lines: list[str]) -> ye.Edit:
    """An entry (``entry``'s lines, its name first) added among a materialization's own pages: its ``dashboards:`` (a
    declared materialization, in the file it is defined in) or ``pages: P:`` in the main file (a built-in's, which no file
    defines), within ``holder`` (``items:``, ``kinds:``) when given; each holder made when it is not there."""
    body = [x[2:] for x in lines]                      # NAME: then its keys, one level in
    inner = [f"{holder}:", *("  " + x for x in body)] if holder else body
    if not name.startswith("ergostat."):
        f, at = _materialization_line(spec, name)
        ls = ye.lines_of(f)
        own = ye.key_line(ls, at, "dashboards")
        if own is None:
            return ye.set_key(f, at, "dashboards", inner)
        if re.search(r":\s*\{", ls[own - 1]):
            raise ye.EditError(f"{f.name}:{own}: materialization {name}'s dashboards are written on one line ({{...}}); "
                               "write them out a key a line first")
    else:
        f = Path(p.model.path)
        ls = ye.lines_of(f)
        top = next((i + 1 for i, x in enumerate(ls) if re.match(r"^pages\s*:\s*(#.*)?$", x)), None)
        if top is None:
            return ye.add_entries(f, "pages", [[f"  {name}:", *("    " + x for x in inner)]])
        own = ye.key_line(ls, top, name)
        if own is None:
            return ye.set_key(f, top, name, inner)
    if holder is None:
        return ye.set_key(f, own, body[0].strip().rstrip(":"), [x[2:] for x in body[1:]])
    at = ye.key_line(ls, own, holder)
    if at is None:
        return ye.set_key(f, own, holder, body)
    return ye.set_key(f, at, body[0].strip().rstrip(":"), [x[2:] for x in body[1:]])


def _removal(p, spec, target: tuple) -> tuple[str, ye.Edit]:
    """The saved dashboard taken out of the YAML (with the ``dashboards:`` it leaves empty): ergostat's own is drawn
    in its place again."""
    full = _full(target)
    old = spec.pages.get(target[1]) if target[0] == "page" else \
        spec.item_pages.get(target[1], {}).get(target[2]) if target[0] == "item" else \
        spec.kind_pages.get(target[1], {}).get(target[2]) if target[0] == "kind" else spec.dashboards.get(full)
    if target[0] in ("item", "kind") and (old is None or old.where is None):
        raise pr.ProposalError(f"not reset: {target[1]} has no own page for " + (f"its item {target[2]}" if target[0] == "item"
                               else f"every {target[2]} item") + " in the model")
    if target[0] in ("item", "kind") or (target[0] == "materialization" and target[1].startswith("ergostat.")
                                         and old is not None and old.where is not None):
        return full, _item_removal(spec, old)             # (a built-in's own: under pages: P:)
    if old is None or old.where is None:
        raise pr.ProposalError(f"not reset: no {'page' if target[0] == 'page' else 'dashboard'} {full} is saved in "
                               "the model")
    f, at = Path(old.where.file), old.where.line
    ls = ye.lines_of(f)
    end, _ = ye.children(ls, at)
    if target[0] == "materialization":
        _, pat = _materialization_line(spec, target[1])
        holder = ye.key_line(ls, pat, "dashboards")
    else:
        key = "pages" if target[0] == "page" else "dashboards"
        holder = next((i for i in range(at - 1, 0, -1) if re.match(rf"^{key}\s*:\s*(#.*)?$", ls[i - 1])), None)
    if holder is not None:
        hend, _ = ye.children(ls, holder)
        said = lambda xs: [x for x in xs if x.strip() and not x.strip().startswith("#")]   # noqa: E731
        if len(said(ls[holder:hend])) == len(said(ls[at - 1:end])):
            return full, ye.Edit(str(f), [ye.Hunk(holder, ls[holder - 1:hend], [])])     # it was the only one
    return full, ye.Edit(str(f), [ye.Hunk(at, ls[at - 1:end], [])])


def _item_removal(spec, old) -> ye.Edit:
    """One item's own page (or every item of a kind's, or a built-in's own list or show) taken out, with the ``items:``
    (``kinds:``) it leaves empty, and the holder that leaves empty (the materialization's ``dashboards:``, or ``pages: P:``
    and ``pages:``)."""
    f, at = Path(old.where.file), old.where.line
    ls = ye.lines_of(f)
    said = lambda xs: [x for x in xs if x.strip() and not x.strip().startswith("#")]   # noqa: E731
    lo, hi = at, ye.children(ls, at)[0]                # what goes: this entry, and each holder it alone fills
    for _ in range(3):                                 # items:, then dashboards: (or pages: P:), then pages:
        base = ye.indent(ls[lo - 1])
        up = next((i for i in range(lo - 1, 0, -1) if ls[i - 1].strip() and not ls[i - 1].lstrip().startswith("#")
                   and ye.indent(ls[i - 1]) < base), None)
        if up is None:
            break
        uend, _ = ye.children(ls, up)
        if len(said(ls[up:uend])) != len(said(ls[lo - 1:hi])):
            break
        lo, hi = up, uend
        if ls[up - 1].strip().split(":")[0] in ("dashboards", "pages"):     # the last holder of either kind
            break
    return ye.Edit(str(f), [ye.Hunk(lo, ls[lo - 1:hi], [])])


def _change(p, spec, target: tuple, edit: ye.Edit, title: str, made_by: str, scope: str, words: str,
            model: bool = False) -> dict:
    """The edit as one display change made by ``made_by``, waiting for Accept. Refused (``ProposalError``) when the
    model it leaves does not pass ``check``, or when it would change anything but dashboards. ``model``: a
    materialization's definition (``save_materialization``), a change to the model itself, of the kind it is."""
    from .improve import finding_id, kind_of
    try:
        texts = tr.texts_after([edit])
    except (ye.EditError, tr.TrialError) as e:
        raise pr.ProposalError(f"not kept: {e}") from None
    after, problems = tr.compiled(p.model.path, texts, findings=True)
    errors = [str(x) for x in problems if x.level == "error"]
    if errors:
        raise pr.ProposalError("not kept: the dashboard it declares does not pass check: " + "; ".join(errors[:3]))
    if model:
        kind = kind_of(spec, after, "structure")
    else:
        bad = beside(texts)
        if bad or kind_of(spec, after, "display") != "display":
            raise pr.ProposalError("not a display change: " + (f"it changes {', '.join(bad)}" if bad else
                                   "it changes nothing of dashboards: (kept as it is already)"))
        kind = "display"
    _, was = tr.compiled(p.model.path, {}, findings=True)
    seen = {finding_id(x.code, x.about) for x in was if x.level != "error"}
    new = sorted({finding_id(x.code, x.about) for x in problems if x.level != "error"} - seen)
    v = ver.version(spec)
    full = _full(target)
    x = {"kind": kind, "made_by": made_by, "scope": scope, "scope_words": words,
         "title": title, "target": f"materialization.{full}" if model else f"dashboard.{full}",
         "parts": [f"materialization.{full}"] if model else [], "touched": [],
         "reason": "a materialization defined where its items are drawn, tried on the record before it was saved" if model
         else "a dashboard changed where it is drawn: it changes dashboards alone (no dynamics, no replay)",
         "change": "a materialization's definition: how the record's events fold into its items" if model
         else "a dashboard declared: what the page shows",
         "findings": {"answered": [], "new": new, "notes_answered": [], "notes_new": []},
         "edit": pr._joined([edit]), "status": "pending", "created": time.time(), "structure": ver.structure(spec), "version": v}
    hunks = [y for h in edit.hunks for y in (*h.old, "->", *h.new)]
    with pr.locked(p):                                 # read again under the lock: the judge records here too
        props = pr.stored(p)
        pid = pr._id(kind, full, v, hunks)
        if (props.get(pid) or {}).get("status") not in (None, "pending"):
            pid = pr._id(kind, full, v, hunks, time.time())          # kept again after it was decided: a new change
        props[pid] = x = {**x, "id": pid}
        pr.save(p, props)
    return x


def _made(p, spec, draft) -> tuple[tuple, ye.Edit]:
    target = target_of(spec, draft)
    system = ""
    if target[0] == "dashboard":                   # a system's: named SYSTEM.NAME, its entry NAME in its file
        system = system_of(spec, draft)
        local = str(draft.get("name") or "")
        if system and local.startswith(system + "."):
            local = local[len(system) + 1:]
        draft = {**draft, "name": local} if local else draft
    if target[0] in ("item", "kind"):                 # its key as YAML reads it back (``"1":``), in place of the name
        _, lines = entry(spec, draft, own="item")
        lines = [f"  {_key_line(target[2])}:", *lines[1:]]
    else:
        _, lines = entry(spec, draft, own=target[2] if target[0] == "materialization" else target[1] if target[0] == "page"
                         else None)
        name = lines[0].strip().rstrip(":")
    if target[0] == "dashboard":
        full = f"{system}.{name}" if system else name
        target = ("dashboard", full)
        if draft.get("new") and full in spec.dashboards:
            raise pr.ProposalError(f"not saved: a dashboard named {full} is in the model already; name this one otherwise")
    try:
        return target, _edit(p, spec, target, lines, system)
    except ye.EditError as e:
        raise pr.ProposalError(f"not kept: {e}") from None


def keep(p, draft) -> dict:
    """The owner's Keep: the draft made one display change, made by the owner, waiting for their Accept. Refused
    (``ProposalError``) when the model it leaves does not pass ``check``, or when it would change anything but
    dashboards."""
    spec = p.model.spec
    target, edit = _made(p, spec, draft)
    full = _full(target)
    return _change(p, spec, target, edit, f"Keep the dashboard {full}", "owner", "keep",
                   "the owner's Keep, of a dashboard drawn on the page")


def save(p, draft, snap: dict, by: str = "owner") -> dict:
    """The owner's Save, where the dashboard is drawn: written at once. The same display change as ``keep`` (the same
    checks: it must pass ``check`` and change nothing but dashboards), made by whoever saves and accepted by them in
    the same step, as Accept writes any change (``proposals.accept``)."""
    spec = p.model.spec
    target, edit = _made(p, spec, draft)
    full = _full(target)
    x = _change(p, spec, target, edit, f"Save the dashboard {full}", by, "save", "saved where it is drawn, on the page")
    return {**pr.accept(p, x["id"], snap, by=by), "dashboard": full}


def reset(p, draft, snap: dict, by: str = "owner") -> dict:
    """The saved dashboard taken out of the YAML, so ergostat's own is drawn in its place again: a display change made
    and accepted at once, as ``save``."""
    spec = p.model.spec
    d = draft if isinstance(draft, dict) else {}
    target = target_of(spec, d)
    if target[0] == "dashboard":
        system, name = system_of(spec, d), str(d.get("name") or "")
        target = ("dashboard", f"{system}.{name}" if system and not name.startswith(system + ".") else name)
    try:
        full, edit = _removal(p, spec, target)
    except ye.EditError as e:
        raise pr.ProposalError(f"not reset: {e}") from None
    x = _change(p, spec, target, edit, f"Reset the dashboard {full} to ergostat's", by, "save",
                "reset where it is drawn, on the page")
    return {**pr.accept(p, x["id"], snap, by=by), "dashboard": full}


def save_materialization(p, draft, snap: dict, by: str = "owner") -> dict:
    """The owner's Save of a materialization's definition from its own page (``{name, yaml, system?, new?}``: the YAML its
    body, as the page's Definition editor holds it), put in place of the materialization (its ``dashboards:`` kept) or, a
    new one, at the end of ``materializations:`` in its system's file (else the main file), the parts that changed dated
    ``# updated YYYY-MM-DD`` (the materialization, its query, each events entry) and the rest kept as written (``spec/dated.py``).
    Not a display change: a change
    to the model, made by the owner and accepted in the same step, as Accept writes any (``proposals.accept``);
    refused when the model it leaves does not pass ``check``."""
    from ..spec import trying
    d = draft if isinstance(draft, dict) else {}
    name, text = str(d.get("name") or ""), d.get("yaml")
    if not isinstance(text, str):
        raise pr.ProposalError("not saved: {name, yaml}: the materialization's name and its body as YAML")
    spec = p.model.spec
    system = system_of(spec, d) if d.get("system") else ""
    if d.get("new") and name in spec.items:
        raise pr.ProposalError(f"not saved: a materialization named {name} is in the model already; name this one otherwise")
    try:
        import datetime
        _, edit, errors = trying.compiled(p, name, text, system, today=datetime.date.today().isoformat())
    except trying.TryError as e:
        raise pr.ProposalError(f"not saved: {e}") from None
    if errors:
        raise pr.ProposalError("not saved: it does not pass check: " + "; ".join(
            (f"line {e['line']}: " if e.get("line") else "") + e["message"] for e in errors[:3]))
    x = _change(p, spec, ("dashboard", name), edit, f"Save the materialization {name}", by, "save",
                "saved where its items are drawn, on the page", model=True)
    return {**pr.accept(p, x["id"], snap, by=by), "materialization": name}
