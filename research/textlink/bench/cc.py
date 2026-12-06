"""A Claude Code transcript (its ``.jsonl``) as a bench session, as ergostat would record it: its lines as the
``claude.*`` events (transcripts.py ``line_event``), a ``session.started`` with its folder, and as items the objects
its calls were on (claude_objects.py: files, test commands, todos, commits, pull requests), each with the fields their
events give (a file's path, a test's command, a todo's subject, a commit's subject and branch). Issues the person's
tracker has can be added (``issues``). Labels written as ``file:REL``, ``test:COMMAND``, ``todo:N``, ``commit:SHA``,
``pr:N``, ``issue:N`` become those items' ids.

    python3 cc.py OUT.json IN.jsonl[:LABELS.json] ... --source NAME"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from ergostat import claude_objects as co  # noqa: E402
from ergostat.transcripts import line_event  # noqa: E402


def session(path: Path, name: str, issues: list | None = None) -> dict:
    """The transcript at ``path`` as a bench session named ``name`` (its owner ``cc-<name>``), no labels."""
    owner = "cc-" + name
    item = f"session/{owner}"
    raw = path.read_text(errors="ignore").splitlines()
    cwd = ""
    for r in raw:
        try:
            cwd = json.loads(r).get("cwd") or ""
        except (ValueError, AttributeError):
            continue
        if cwd:
            break
    evs: list[dict] = [{"id": f"{name}-start", "type": "session.started", "item": item, "data": {"workdir": cwd}}]
    seen: set = set()
    st = {**co.fresh(), "cwd": cwd}
    t = 0.0
    sub = "/subagents/" in str(path)                # (a subagent's own transcript: every line is a side chain)
    for n, r in enumerate(raw, 1):
        if sub and '"isSidechain":true' in r.replace(" ", ""):
            try:
                x = json.loads(r)
                x.pop("isSidechain", None)
                r = json.dumps(x)
            except ValueError:
                pass
        e = line_event(item, r, n, path.name, seen, t)
        t = e.get("at") or t
        e["time"] = t
        evs.append(e)
        try:
            co.label(json.loads(r), st)
        except (ValueError, AttributeError, TypeError):
            pass
    items: dict[str, dict] = {}
    for event, it, data in st["news"]:
        iid = it.replace("{owner}", owner)
        kind = iid.split("/", 1)[0]
        if kind not in ("file", "test", "todo", "commit", "pr"):
            continue
        f = items.setdefault(iid, {"id": iid, "kind": kind, "state": "", "fields": {}, "first": None})
        f["state"] = event.split(".", 1)[1]
        for k in ("path", "suite", "subject", "branch", "number"):
            if data.get(k) not in (None, ""):
                f["fields"][k] = data[k]
        if f["first"] is None:
            f["first"] = 0.0
    for i in issues or ():
        iid = f"issue/{i['number']}"
        items[iid] = {"id": iid, "kind": "issue", "state": "open", "fields": {"title": i["title"]}, "first": None}
    for e in evs:                                   # (an item exists from the start: the bench's times are the lines')
        pass
    return {"name": name, "items": list(items.values()), "events": evs, "owner": owner, "cwd": cwd}


def item_of(label: str, owner: str) -> str:
    kind, _, v = label.partition(":")
    if kind == "file":
        return f"file/{owner}/{v}"
    if kind == "test":
        sig = co.suite_of(v) or v
        return f"test/{owner}/{hashlib.sha1(sig.encode()).hexdigest()[:8]}"
    if kind == "todo":
        return f"todo/{owner}/{v}"
    if kind == "commit":
        return f"commit/{v[:12]}"
    return f"{kind}/{v}"


def labelled(path: Path, labels: Path, source: str) -> dict:
    lab = json.loads(labels.read_text())
    s = session(path, lab.get("session") or path.stem, lab.get("issues"))
    s["source"] = source
    by_uuid: dict[str, list[str]] = {}
    lines = {}
    for n, r in enumerate(path.read_text(errors="ignore").splitlines(), 1):
        try:
            lines[n] = json.loads(r).get("uuid")
        except (ValueError, AttributeError):
            pass
    for e in s["events"]:                           # (each text's key, found by its line's uuid)
        d = e.get("data") or {}
        for where in ("messages", "thinking"):
            for n, m in enumerate(d.get(where) or ()):
                by_uuid.setdefault(str(lines.get(m.get("line"))), [])
                k = f"{e['id']}/{where}/{n}"
                if k not in by_uuid[str(lines.get(m.get("line")))]:
                    by_uuid[str(lines.get(m.get("line")))].append(k)
    known = {i["id"] for i in s["items"]}
    out, missing = {}, []
    for u, x in (lab.get("labels") or {}).items():
        items = [item_of(v, s["owner"]) for v in x.get("items") or ()]
        doubt = [item_of(v, s["owner"]) for v in x.get("doubtful") or ()]
        missing += [v for v in items + doubt if v not in known]
        for k in by_uuid.get(u, ()):
            out[k] = {"items": [i for i in items if i in known], "doubtful": [i for i in doubt if i in known]}
    s["labels"] = out
    if missing:
        print(f"{s['name']}: {len(missing)} labels name no item ({sorted(set(missing))[:5]})", file=sys.stderr)
    return s


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("inputs", nargs="+", help="IN.jsonl:LABELS.json")
    ap.add_argument("--source", default="cc")
    a = ap.parse_args()
    out = []
    for x in a.inputs:
        j, _, lab = x.partition(":")
        out.append(labelled(Path(j), Path(lab), a.source) if lab else {**session(Path(j), Path(j).stem),
                                                                         "source": a.source, "labels": {}})
    Path(a.out).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
