"""Natural labels (source a) on real Claude Code transcripts, as content-free numbers only: how many assistant texts
are written just before a call on a file, and how often the linker, the call hidden, names that file. The files are
the session's items (``file/<path>``, a file any call of the session read or changed). Nothing of a transcript is
printed or kept: no word, no path, no name; only counts and rates. Run by hand, never by a test.

    python3 realstats.py ~/.claude/projects --most 300"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from ergostat.chatlink import Index, link_texts  # noqa: E402
from ergostat.transcripts import line_event  # noqa: E402

PATHS = ("file_path", "path", "notebook_path")
FILE_TOOLS = ("Read", "Edit", "Write", "MultiEdit", "NotebookEdit")


def session(path: Path) -> tuple[list, list]:
    evs, files = [], {}
    seen: set = set()
    for n, raw in enumerate(path.read_text(errors="ignore").splitlines(), 1):
        e = line_event("session/x", raw, n, "f", seen, 0.0)
        for c in (e.get("data") or {}).get("tool_calls") or ():
            inp = c.get("input") if isinstance(c.get("input"), dict) else {}
            p = next((inp[k] for k in PATHS if isinstance(inp.get(k), str)), None)
            if p and c.get("name") in FILE_TOOLS:
                iid = "file/" + p.lstrip("/")
                files[iid] = {"id": iid, "kind": "file", "fields": {}}
                c["input"] = {"item": iid}
            else:
                c["input"] = {}
        evs.append(e)
    return evs, list(files.values())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--most", type=int, default=300)
    a = ap.parse_args()
    paths = sorted(Path(a.root).glob("*/*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[: a.most]
    n = hit = top = sessions = texts = 0
    by: dict = {}
    for p in paths:
        try:
            evs, items = session(p)
        except (OSError, ValueError):
            continue
        if not items:
            continue
        sessions += 1
        ix = Index(items)
        shown = link_texts(evs, ix)
        hidden = {(t.event, t.where, t.n): t for t in link_texts(evs, ix, hide_calls=True)}
        for t in shown:
            if t.role != "assistant":
                continue
            texts += 1
            if len(t.after) != 1:
                continue
            h = hidden[(t.event, t.where, t.n)]
            got = [x for x in h.links if x["confidence"] >= 0.5]
            n += 1
            ok = t.after[0] in {x["item"] for x in got}
            hit += ok
            top += bool(got) and got[0]["item"] == t.after[0]
            for x in got:
                if x["item"] == t.after[0]:
                    by[x["method"]] = by.get(x["method"], 0) + 1
    print(json.dumps({"sessions": sessions, "assistant_texts": texts, "texts_before_one_file_call": n,
                      "recall": round(hit / n, 3) if n else None, "top1": round(top / n, 3) if n else None,
                      "found_by": by}))


if __name__ == "__main__":
    main()
