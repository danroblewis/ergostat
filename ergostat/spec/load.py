"""Reading ``ergostat.yaml`` and the files it includes into one merged document, keeping where each
thing was written (file and line), so every error can point at it (SPEC §2)."""

from __future__ import annotations

import contextlib
import contextvars
import glob
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import files

FILE = "ergostat.yaml"
LOCAL = "ergostat.local.yaml"     # beside the main file, untracked: this machine's settings only (SPEC §2)
PER_MACHINE = {"web": None, "intake": {"bind", "allow"}, "runs": {"outlive_engine"}}   # what LOCAL may set (and keys)
SECTIONS = ("sources", "systems", "materializations", "parameters", "auxiliaries", "variables", "stocks", "flows", "goals", "blocks", "agents",
            "loops", "claims", "contexts", "actions", "workspaces", "compute", "leases", "daemons", "operating", "processes")
SINGULAR = {"auxiliaries": "auxiliary", "variables": "auxiliary", "claims": "check",   # variables: the old name of auxiliaries
            "contexts": "context", "actions": "action", "workspaces": "workspace", "compute": "compute pool", "leases": "lease terms of",
            "daemons": "daemon", "operating": "operating state", "processes": "process"}
TOP = {"name", "purpose", "functions", "include", "keep", "messages", "storage", "intake", "web", "notify",
       "defaults", "uses", "library", "libraries", "budget", "operating", "runs", "dashboards", "page-design", "pages",
       "page-solver", "goal-types", *SECTIONS}


TEXTS: contextvars.ContextVar[dict | None] = contextvars.ContextVar("ergostat_spec_texts", default=None)


@contextlib.contextmanager
def texts(over: dict):
    """Read these files' text from ``over`` (path → text) instead of the disk, in this thread only: a
    change tried on the model before it is written (a proposal simulated, or checked)."""
    tok = TEXTS.set({Path(k).resolve(): v for k, v in over.items()})
    try:
        yield
    finally:
        TEXTS.reset(tok)


class SpecError(Exception):
    """One or more errors, each with where it was written."""

    def __init__(self, errors: list[Problem]):
        self.errors = errors
        super().__init__("\n".join(str(e) for e in errors))


@dataclass
class Where:
    file: Path
    line: int

    def __str__(self) -> str:
        return f"{self.file.name}:{self.line}"


@dataclass
class Problem:
    level: str                 # error, finding
    message: str
    where: Where | None = None
    code: str = ""             # a short name for the kind of problem: missing-feedback, unknown-key
    about: str = ""            # the reference it is about: goal.disk-headroom
    items: list = field(default_factory=list)   # the open items about that part (spec/about.py)

    def __str__(self) -> str:
        return f"{self.where}: {self.message}" if self.where else self.message


class Map(dict):
    """A YAML mapping that remembers the line of each key, and its own."""

    where: Where | None = None
    lines: dict

    def at(self, key) -> Where | None:
        return self.lines.get(key, self.where) if hasattr(self, "lines") else self.where


def _base() -> type:
    """libyaml's safe loader when PyYAML was built with it (no dependency of its own: it scans and parses in C, the
    nodes, their marks and styles the same; the construction below is still Python), else PyYAML's own."""
    return yaml.CSafeLoader if getattr(yaml, "__with_libyaml__", False) and hasattr(yaml, "CSafeLoader") else yaml.SafeLoader


def _loader(path: Path, problems: list[Problem], base: type | None = None):
    from .yaml12 import ambiguous

    class Loader(base or _base()):
        key = False                      # constructing a mapping's key

        def construct_object(self, node, deep=False):
            got = super().construct_object(node, deep=deep)
            if isinstance(node, yaml.ScalarNode) and not node.style:            # plain, not quoted (libyaml: "")
                said = ambiguous(node.value, got, self.key)
                if said:
                    problems.append(Problem("finding", said, Where(path, node.start_mark.line + 1), "yaml-1.1"))
            return got

    def mapping(loader, node, deep=False):
        m = Map()
        m.where = Where(path, node.start_mark.line + 1)
        m.lines = {}
        loader.flatten_mapping(node)
        for k_node, v_node in node.value:
            loader.key = True
            try:
                k = loader.construct_object(k_node, deep=True)
            finally:
                loader.key = False
            if k in m:
                problems.append(Problem("error", f"{k!r} is written twice in the same map (the second would win silently)",
                                        Where(path, k_node.start_mark.line + 1), "duplicate-key"))
            m[k] = loader.construct_object(v_node, deep=True)
            m.lines[k] = Where(path, k_node.start_mark.line + 1)
        return m

    Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
    # YAML 1.1 reads yes/no/on/off as booleans; the spec is YAML 1.2, where only true/false are
    Loader.yaml_implicit_resolvers = {k: [(t, r) for t, r in v if t != "tag:yaml.org,2002:bool"]
                                      for k, v in yaml.SafeLoader.yaml_implicit_resolvers.items()}
    import re
    Loader.add_implicit_resolver("tag:yaml.org,2002:bool", re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"),
                                 list("tTfF"))
    return Loader


@dataclass
class Document:
    """Everything the files say, merged: each section a map of name to its definition, and where
    each name was defined."""

    root: Path
    name: str
    files: list[Path] = field(default_factory=list)
    keep: object = None
    messages: object = None          # messages: how the owner's messages are routed (SPEC §12h), in one file
    messages_at: Where | None = None
    storage: object = None
    functions: object = None         # functions: the model's own fold functions, Python files (main file only, SPEC §5a)
    functions_at: Where | None = None
    purpose: str = ""                # what the whole model is for (main file only): goals trace to it (SPEC §4a)
    intake: object = None            # intake: what may push events to the running ergostat (main file only)
    web: object = None               # web: the page's public names and their login (main file only)
    notify: object = None            # notify: where what waits on a person is sent (main file only)
    budget: object = None            # budget: the day's AI budget runs reserve from (main file only, SPEC §9.9)
    budget_at: Where | None = None
    operating: object = None         # operating: when the owner reads as away (main file only, SPEC §12k)
    operating_at: Where | None = None
    runs: object = None              # runs: how a run is held, outliving the engine or not (main file only, SPEC §9.1)
    page_design: object = None       # page-design: the set of default dashboards the page draws (main file only)
    page_design_at: Where | None = None
    page_solver: object = None       # page-solver: the page constraint model's thresholds and families (main file only)
    page_solver_at: Where | None = None
    pages: object = None             # pages: the project's own default pages, over the design's (main file only)
    pages_at: Where | None = None
    sections: dict[str, dict[str, Map]] = field(default_factory=lambda: {s: {} for s in SECTIONS})
    defined: dict[tuple[str, str], Where] = field(default_factory=dict)
    defaults: dict[tuple[str, str], dict] = field(default_factory=dict)   # what the defining file's defaults: were
    problems: list[Problem] = field(default_factory=list)
    library: list[Path] = field(default_factory=list)   # the folders of templates (library:, main file only)
    untrusted: set[Path] = field(default_factory=set)   # of them, those not the owner's: {folder: PATH} (SPEC §2a)
    fetched: list = field(default_factory=list)         # the templates of libraries: (fetched, checked), in its order
    refused: dict[str, tuple[str, str]] = field(default_factory=dict)   # each library refused: its code and reason
    libraries: list[str] = field(default_factory=list)  # the names under libraries:, loaded or refused
    listed: dict[str, dict] = field(default_factory=dict)      # each library as load read it (fetched.described)
    uses: dict[str, dict] = field(default_factory=dict)  # each template instance: its template, values, stand-ins, where
    remotes: dict[str, dict] = field(default_factory=dict)  # each remote system: its url, version, parts (SPEC §4c)
    soft: set[tuple[str, str]] = field(default_factory=set)  # what a once template made that a declaration may replace
    local: dict[str, Where] = field(default_factory=dict)    # each per-machine setting LOCAL set: where it was written
    dashboards: dict[str, tuple] = field(default_factory=dict)   # dashboards: name (SYSTEM.NAME) → (its map, where, system)
    goal_types: object = None        # goal-types: the owner's own goal types, name → file (main file only, SPEC §8)
    goal_types_at: Where | None = None
    goal_made: dict[str, dict] = field(default_factory=dict)   # each goal with a goal type's section: its type, values, parts


def current(data, path: Path, problems: list[Problem]):
    """A file's data with its old words as the new (``projections:`` as ``materializations:``, oldwords.py), and a note
    saying so."""
    from .. import oldwords
    found: list = []
    try:
        data = oldwords.model(data, found)
    except oldwords.Both as e:
        problems.append(Problem("error", str(e), e.map.at(e.old), "both-words"))
        return None
    if found:
        at, n = sorted((w.line, k) for w, k in found), len(found)
        words = " and ".join(f"{k}: is the old word for {oldwords.KEYS[k]}:" for k in dict.fromkeys(k for _, k in at))
        note = Problem("note", f"{words} ({n} key{'s' if n != 1 else ''} in this file, read as the new); `ergostat check "
                               "--migrate-queries --write` rewrites the file", Where(path, at[0][0]), "old-word")
        note.renamed = at                    # (each key's line: oldwords.migrate)
        problems.append(note)
    return data


def read_file(path: Path, problems: list[Problem]):
    data = _read(path, problems)
    return data if data is None else current(data, path, problems)


def _read(path: Path, problems: list[Problem]):
    try:
        over = TEXTS.get()
        text = over[path.resolve()] if over and path.resolve() in over else files.read_text(path)
    except OSError as e:
        problems.append(Problem("error", f"cannot read {path}: {e.strerror or e}", None, "unreadable"))
        return None
    try:
        n = len(problems)
        try:
            return yaml.load(text, Loader=_loader(path, problems))   # noqa: S506 (a SafeLoader subclass)
        except yaml.YAMLError:
            if _base() is yaml.SafeLoader:
                raise
            del problems[n:]                         # not valid YAML: said in PyYAML's own words, read again by it
            return yaml.load(text, Loader=_loader(path, problems, yaml.SafeLoader))   # noqa: S506
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        what = getattr(e, "problem", None) or str(e)
        problems.append(Problem("error", f"not valid YAML: {what}", Where(path, mark.line + 1) if mark else Where(path, 1),
                                "yaml"))
        return None


def load(main: Path) -> Document:
    main = main.resolve()
    doc = Document(root=main.parent, name=main.parent.name)
    seen: set[Path] = set()

    def take(path: Path, top: bool, via: Where | None) -> None:
        if path in seen:
            doc.problems.append(Problem("error", f"{path.name} is included more than once (or includes itself)", via,
                                        "include-twice"))
            return
        seen.add(path)
        doc.files.append(path)
        data = read_file(path, doc.problems)
        if data is None:                     # an empty file, or one that did not read (already reported)
            return
        if not isinstance(data, dict):
            doc.problems.append(Problem("error", "the file must be a map of sections (stocks:, flows:, goals:, blocks: ...)",
                                        Where(path, 1), "not-a-map"))
            return
        for k in data:
            if k == "remotes":
                doc.problems.append(Problem("error", "remotes: is not a section: a remote is a system, written under "
                                            "systems: as NAME: {remote: {url: ..., token-file: ...}} (SPEC §4c)",
                                            data.at(k), "unknown-key"))
            elif k not in TOP:
                doc.problems.append(Problem("error", f"unknown section {k!r} (known: {', '.join(sorted(TOP))})",
                                            data.at(k), "unknown-key"))
        if "name" in data:
            if top:
                doc.name = str(data["name"])
            else:
                doc.problems.append(Problem("error", "name: belongs in the main file only", data.at("name"), "name-in-include"))
        if "purpose" in data:
            if top:
                doc.purpose = str(data["purpose"] or "")
            else:
                doc.problems.append(Problem("error", "purpose: belongs in the main file only", data.at("purpose"),
                                            "purpose-in-include"))
        if "functions" in data:
            if top:
                doc.functions, doc.functions_at = data["functions"], data.at("functions")
            else:
                doc.problems.append(Problem("error", "functions: belongs in the main file only (the owner's own code)",
                                            data.at("functions"), "functions-in-include"))
        if "storage" in data:
            if top:
                doc.storage = data["storage"]
            else:
                doc.problems.append(Problem("error", "storage: belongs in the main file only", data.at("storage"), "storage-in-include"))
        if "intake" in data:
            if top:
                doc.intake = data["intake"]
            else:
                doc.problems.append(Problem("error", "intake: belongs in the main file only", data.at("intake"), "intake-in-include"))
        if "web" in data:
            if top:
                doc.web = data["web"]
            else:
                doc.problems.append(Problem("error", "web: belongs in the main file only", data.at("web"), "web-in-include"))
        if "notify" in data:
            if top:
                doc.notify = data["notify"]
            else:
                doc.problems.append(Problem("error", "notify: belongs in the main file only", data.at("notify"), "notify-in-include"))
        if "budget" in data:
            if top:                          # written but empty: {} (its keys missing, each an error), never no budget
                doc.budget = data["budget"] if data["budget"] is not None else {}
                doc.budget_at = data.at("budget")
            else:
                doc.problems.append(Problem("error", "budget: belongs in the main file only", data.at("budget"),
                                            "budget-in-include"))
        if "operating" in data:
            if top:
                doc.operating, doc.operating_at = data["operating"], data.at("operating")
            else:
                doc.problems.append(Problem("error", "operating: belongs in the main file only", data.at("operating"),
                                            "operating-in-include"))
        if "runs" in data:
            if top:
                doc.runs = data["runs"]
            else:
                doc.problems.append(Problem("error", "runs: belongs in the main file only", data.at("runs"), "runs-in-include"))
        if "page-design" in data:
            if top:
                doc.page_design, doc.page_design_at = data["page-design"], data.at("page-design")
            else:
                doc.problems.append(Problem("error", "page-design: belongs in the main file only", data.at("page-design"),
                                            "page-design-in-include"))
        if "page-solver" in data:
            if top:
                doc.page_solver, doc.page_solver_at = data["page-solver"], data.at("page-solver")
            else:
                doc.problems.append(Problem("error", "page-solver: belongs in the main file only", data.at("page-solver"),
                                            "page-solver-in-include"))
        if "pages" in data:
            if top:
                doc.pages, doc.pages_at = data["pages"], data.at("pages")
            else:
                doc.problems.append(Problem("error", "pages: belongs in the main file only", data.at("pages"),
                                            "pages-in-include"))
        if "goal-types" in data:
            if top:
                doc.goal_types, doc.goal_types_at = data["goal-types"], data.at("goal-types")
            else:
                doc.problems.append(Problem("error", "goal-types: belongs in the main file only", data.at("goal-types"),
                                            "goal-types-in-include"))
        if "keep" in data:
            if top:
                doc.keep = data["keep"]
            else:
                doc.problems.append(Problem("error", "keep: belongs in the main file only", data.at("keep"), "keep-in-include"))
        if "messages" in data:
            if doc.messages is not None:
                doc.problems.append(Problem("error", f"messages: is written twice (here and at {doc.messages_at}); keep one",
                                            data.at("messages"), "defined-twice"))
            else:
                doc.messages, doc.messages_at = data["messages"], data.at("messages")
        defaults = data.get("defaults") or {}
        if not isinstance(defaults, dict) or set(defaults) - {"system"}:
            doc.problems.append(Problem("error", "defaults: may only set system:", data.at("defaults"), "bad-defaults"))
            defaults = {}
        if "library" in data:
            if top:
                lib = data["library"]
                for x in lib if isinstance(lib, list) else [lib]:
                    folder = x if isinstance(x, str) else x.get("folder") if isinstance(x, dict) else None
                    trust = "owner" if isinstance(x, str) else x.get("trust", "untrusted") if isinstance(x, dict) else None
                    if isinstance(x, dict) and "untrusted" in x:       # {folder, untrusted: BOOL}: a bool, agreeing with trust:
                        said = {True: "untrusted", False: "owner"}[x["untrusted"]] if type(x["untrusted"]) is bool else None
                        trust = said if x.get("trust", said) == said else None
                    if not isinstance(folder, str) or trust not in ("owner", "untrusted") or \
                            (isinstance(x, dict) and set(x) - {"folder", "trust", "untrusted"}):   # not loaded: never trusted
                        doc.problems.append(Problem(
                            "error", "library: a folder of templates (the owner's), {folder: PATH} (one not marked trusted), "
                            "{folder: PATH, trust: owner} or {folder: PATH, untrusted: true|false}, or a list of them",
                            getattr(x, "where", None) or data.at("library"), "bad-library"))
                        continue
                    doc.library.append((path.parent / Path(folder).expanduser()).resolve())
                    if trust != "owner":
                        doc.untrusted.add(doc.library[-1])
            else:
                doc.problems.append(Problem("error", "library: belongs in the main file only", data.at("library"),
                                            "library-in-include"))
        if "libraries" in data:
            if top:
                from ..library import fetched
                fetched.take(doc, data)
            else:
                doc.problems.append(Problem("error", "libraries: belongs in the main file only", data.at("libraries"),
                                            "libraries-in-include"))
        for section in SECTIONS:
            body = data.get(section)
            if body is None:
                continue
            if not isinstance(body, dict):
                doc.problems.append(Problem("error", f"{section}: must be a map, each entry keyed by its name",
                                            data.at(section), "not-a-map"))
                continue
            for name, entry in body.items():
                if section == "systems" and isinstance(entry, dict) and "remote" in entry:
                    from ..remote import compose        # a remote is a system: one another ergostat runs (SPEC §4c)
                    compose.one(doc, str(name), entry, body.at(name), defaults, put)
                    continue
                put(section, name, entry, body.at(name), defaults)
        if data.get("dashboards") is not None:
            from .dashboards import take as dashboards
            dashboards(doc, data, defaults)
        if data.get("uses") is not None:
            from ..library import uses
            uses.take(doc, data, defaults, put)
        inc = data.get("include")
        if inc is None:
            return
        if isinstance(inc, str):
            inc = [inc]
        if not isinstance(inc, list) or not all(isinstance(x, str) for x in inc):
            doc.problems.append(Problem("error", "include: a path, a glob, or a list of them", data.at("include"), "bad-include"))
            return
        for pat in inc:
            full = (path.parent / pat)
            hits = files.glob(path.parent, pat) if glob.has_magic(pat) else [full]
            if not hits:
                doc.problems.append(Problem("error", f"include: {pat} matches no file", data.at("include"), "include-missing"))
            for h in hits:
                if not files.is_file(h):
                    doc.problems.append(Problem("error", f"include: {pat}: no such file", data.at("include"), "include-missing"))
                    continue
                take(h.resolve(), False, data.at("include"))

    def put(section: str, name, entry, w: Where | None, defaults: dict) -> None:
        if (section, name) in doc.soft:           # a once template's system, declared by the model too: the model's stands
            doc.soft.discard((section, name))
            doc.defined.pop((section, name))
        if (section, name) in doc.defined:
            first = doc.defined[(section, name)]
            one = SINGULAR.get(section, section[:-1])
            doc.problems.append(Problem("error", f"{one} {name} is defined twice: here and at {first}", w,
                                        "defined-twice", f"{one}.{name}"))
            return
        if entry is None:
            entry = Map()
            entry.where, entry.lines = w, {}
        doc.defined[(section, name)] = w
        doc.sections[section][name] = entry
        doc.defaults[(section, name)] = dict(defaults)

    take(main, True, None)
    take_local(doc, main.parent / LOCAL)
    if doc.remotes:                          # local references into each remote, checked against what it serves now
        from ..remote import compose
        compose.finish(doc, put)
    from . import goaltypes                  # each goal's goal-type section: the parts it adds (SPEC §8, *Goal types*)
    goaltypes.expand(doc, put)
    return doc


def take_local(doc: Document, path: Path) -> None:
    """This machine's settings (``ergostat.local.yaml``), read after the main file and over it: never required; a key
    that is not per-machine is an error at its line. ``web:`` replaces the main file's; ``intake:``'s keys go over its."""
    try:
        there = files.is_file(path)
    except files.NotKept:                     # a model kept before this file was looked for: it read none
        return
    data = read_file(path, doc.problems) if there else None
    if data is None:
        return
    if not isinstance(data, dict):
        doc.problems.append(Problem("error", f"{LOCAL} must be a map of per-machine settings ({', '.join(PER_MACHINE)})",
                                    Where(path, 1), "not-a-map"))
        return
    for k, v in data.items():
        keys = PER_MACHINE.get(k, ...) if isinstance(k, str) else ...
        if keys is ...:
            doc.problems.append(Problem("error", f"{k!r} is not a per-machine setting: {LOCAL} may set only "
                                        f"{', '.join(PER_MACHINE)}; the model belongs in {FILE}", data.at(k), "not-per-machine"))
        elif keys and not (isinstance(v, dict) and set(v) <= keys):
            doc.problems.append(Problem("error", f"{k}: in {LOCAL} may set only {', '.join(sorted(keys))}", data.at(k),
                                        "not-per-machine"))
        else:
            was = getattr(doc, k)
            if keys and was is not None:      # a map's keys over the main file's (a malformed one left for its own error)
                v = {**was, **v} if isinstance(was, dict) else was
            setattr(doc, k, v)
            doc.local[k] = data.at(k)


def find(start: Path) -> Path | None:
    for d in (start, *start.parents):
        if (d / FILE).is_file():
            return d / FILE
    return None
