"""A finished run, read without changing it: its record (the events), its model as written, and the folds of
ergostat's own items the scorer reads (``ergostat.model-change``, ``ergostat.structure``, ``ergostat.pipeline-change``).

Nothing here opens the run through ergostat's stores, which may write (a segment's indexes built once, locks, a
``repo.json``): the segments (``seg-*.gz``, gzip members of JSON lines) and the head (``head.jsonl``) are read as
files, an ``events.db`` (the SQLite record) opened ``mode=ro&immutable=1``, and the model read as YAML. The model is
compiled (for its materializations, to fold the record through them) from a copy in a temporary folder.

    run = Run.open(HOME_OR_PROJECT_DIR, model=MODEL_DIR_OR_FILE)    # model: repo.json's repo when not given
"""

from __future__ import annotations

import gzip
import json
import re
import shutil
import sqlite3
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

OWN_SOURCES = ("ergostat",)
OWN_PREFIXES = ("ergostat.", "agent.", "block.", "controller.", "loop.", "goal.", "model.", "valve.", "sensor.",
                "setting.", "residual.", "claude.", "session.", "person.")
MC = "ergostat.model-change"
ST = "ergostat.structure"
PC = "ergostat.pipeline-change"
INFERRED_COMMENT = re.compile(r"#\s*inferred:\s*(ergostat\.model-change/[0-9a-z]+)")


def project_dir(path: Path) -> Path:
    """The project's state folder: ``path`` itself when it holds a record, else the one project under an
    ``ERGOSTAT_HOME`` (the newest, when there are several)."""
    path = Path(path)
    if (path / "events").is_dir() or (path / "events.db").exists():
        return path
    subs = [d for d in path.iterdir() if d.is_dir() and ((d / "events").is_dir() or (d / "events.db").exists())]
    if not subs:
        raise FileNotFoundError(f"{path}: no ergostat record here (neither a project's state folder nor a home)")
    return max(subs, key=lambda d: d.stat().st_mtime)


def read_events(pdir: Path) -> list[dict]:
    """Every event of the record, in its order (by seq, then time), each once."""
    seen: dict[str, dict] = {}
    ev = pdir / "events"
    if ev.is_dir():
        for f in sorted(ev.glob("seg-*.gz")) + [ev / "head.jsonl"]:
            if not f.exists():
                continue
            opener = gzip.open if f.suffix == ".gz" else open
            with opener(f, "rt", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue                      # (a head's last line half written when the run was killed)
                    if isinstance(e, dict) and e.get("id") and e.get("type"):
                        seen[e["id"]] = e
    db = pdir / "events.db"
    if db.exists():
        c = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
        try:
            for seq, id_, t, typ, item, src, cby, data in c.execute(
                    "select seq, id, time, type, item, source, causedby, data from events"):
                seen.setdefault(id_, {"seq": seq, "id": id_, "time": t, "type": typ, "item": item, "source": src,
                                      "causedby": cby, "data": json.loads(data) if data else {}})
        finally:
            c.close()
    for e in seen.values():
        if not isinstance(e.get("data"), dict):
            e["data"] = {}
    return sorted(seen.values(), key=lambda e: (e.get("seq") or 0, e["time"]))


def own(e: dict) -> bool:
    """ergostat's own event (its engine's, its blocks' runs, its items'), not the world's."""
    return (e.get("source") in OWN_SOURCES or str(e.get("type") or "").startswith(OWN_PREFIXES))


def folds(events: list[dict], kind: str) -> dict[str, dict]:
    """The items of one of ergostat's own kinds (``ergostat.model-change``...), each its steps in order:
    ``{id: {"state": LAST, "steps": [(time, state, data)], "first": TIME, "data": MERGED}}``."""
    out: dict[str, dict] = {}
    pre = kind + "."
    for e in events:
        t = e["type"]
        if not t.startswith(pre) or not str(e.get("item") or "").startswith(kind + "/"):
            continue
        iid = e["item"].split("/", 1)[1]
        st = t[len(pre):]
        x = out.setdefault(iid, {"state": None, "steps": [], "first": e["time"], "data": {}})
        x["steps"].append((e["time"], st, e.get("data") or {}))
        x["state"] = st
        x["data"].update(e.get("data") or {})
    return out


@dataclass
class Run:
    pdir: Path
    model_file: Path
    events: list[dict]
    doc: dict
    text: str
    meta: dict = field(default_factory=dict)
    _spec: object = None

    @classmethod
    def open(cls, home: Path, model: Path | None = None, meta: dict | None = None) -> Run:
        pdir = project_dir(Path(home))
        if model is None:
            repo = json.loads((pdir / "repo.json").read_text())["repo"]
            model = Path(repo)
        model = Path(model)
        mf = model / "ergostat.yaml" if model.is_dir() else model
        import yaml
        text = mf.read_text()
        return cls(pdir=pdir, model_file=mf, events=read_events(pdir), doc=yaml.safe_load(text) or {}, text=text,
                   meta=dict(meta or {}))

    # --- the model as written

    def section(self, name: str) -> dict:
        v = self.doc.get(name)
        return v if isinstance(v, dict) else {}

    def materialization_changes(self) -> dict[str, str]:
        """Each materialization the model's file marks inferred (a comment, as modelling2 writes it): its change's id."""
        out, cur, inside = {}, None, False
        for line in self.text.splitlines():
            if re.match(r"^materializations:", line):
                inside = True
                continue
            if inside and re.match(r"^\S", line) and not line.startswith("#"):
                inside = False
            if not inside:
                continue
            m = re.match(r"^  ([A-Za-z0-9_.-]+):\s*$", line)
            if m:
                cur = m.group(1)
                continue
            m = INFERRED_COMMENT.search(line)
            if m and cur and cur not in out:
                out[cur] = m.group(1).split("/", 1)[1]
        return out

    def spec(self):
        """The model compiled (ergostat's own compiler), from a copy: for its materializations."""
        if self._spec is None:
            from ergostat import spec as S
            d = Path(tempfile.mkdtemp(prefix="e2e-model-"))
            try:
                shutil.copy(self.model_file, d / "ergostat.yaml")
                self._spec = S.load(d / "ergostat.yaml")
            finally:
                shutil.rmtree(d, ignore_errors=True)
        return self._spec

    # --- the record

    def sources(self) -> set[str] | None:
        """The world's sources: the run's own word (``meta["sources"]``, a replay's), else the model's daemons (each a
        collector, its name its events' source); None: neither, so ergostat's own events are told by their kind."""
        if self.meta.get("sources"):
            return set(self.meta["sources"])
        d = self.section("daemons")
        return set(d) if d else None

    def world(self) -> list[dict]:
        """The world's events (the streams'), not ergostat's own."""
        if getattr(self, "_world", None) is None:
            srcs = self.sources()
            self._world = [e for e in self.events if (e.get("source") in srcs if srcs else not own(e))]
        return self._world

    def first_time(self) -> float | None:
        w = self.world()
        return w[0]["time"] if w else None

    def last_time(self) -> float | None:
        return self.events[-1]["time"] if self.events else None

    def folds(self, kind: str) -> dict[str, dict]:
        return folds(self.events, kind)
