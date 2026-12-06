"""An independently written set (source b2: data/indep/c*.json, written by another agent from a brief that showed no
method of the linker, README round 2) as bench sessions: each turn a resident's prompt (its queue, the operator's
message), each step an assistant's text or a thinking (a "note"), its action a tool call on its item.

    python3 indep.py data/indep.json"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from ergostat.resident.batch import Batch, text as batch_text  # noqa: E402


def convert(path: Path) -> dict:
    d = json.loads(path.read_text())
    name = f"indep-{path.stem}"
    by = {i["id"]: i for i in d["items"]}
    evs, labels, seq = [], {}, [0]

    def ev(type_, data):
        seq[0] += 1
        e = {"id": f"{name}-{seq[0]}", "seq": seq[0], "time": 1000.0 + seq[0], "type": type_, "item": f"session/{name}",
             "data": data}
        evs.append(e)
        return e

    items = [dict(i) for i in d["items"]]
    for n, t in enumerate(d["turns"], 1):
        msgs = []
        if t.get("operator"):
            mid = f"ergostat.message/{path.stem}m{n}"
            msgs = [{"id": mid, "by": "owner", "sent": None, "text": t["operator"]}]
            items.append({"id": mid, "kind": "ergostat.message", "fields": {"text": t["operator"], "by": "owner"},
                          "name": t["operator"]})
        b = Batch(turn=n, why="items", seq=n, messages=msgs,
                  items=[{"id": q, "state": by[q].get("state") or "new", "fields": dict(by[q].get("fields") or {}),
                          "new": [], "unhandled": 0, "waiting": None, "fresh": True} for q in t.get("queue") or () if q in by])
        e = ev("claude.message", {"messages": [{"role": "user", "text": batch_text(b, "agent")}]})
        lab = {"items": sorted(set(t.get("queue") or ()) | {m["id"] for m in msgs}), "doubtful": []}
        if msgs:
            lab["owner"] = {"text": t["operator"], "items": t.get("operator_refs") or [], "doubtful": []}
        labels[f"{e['id']}/messages/0"] = lab
        for s in t.get("steps") or ():
            if s.get("kind") == "note":
                e = ev("claude.thinking", {"thinking": [{"text": s["text"]}]})
                k = f"{e['id']}/thinking/0"
            else:
                e = ev("claude.message", {"messages": [{"role": "assistant", "text": s["text"]}]})
                k = f"{e['id']}/messages/0"
            labels[k] = {"items": sorted(set(s.get("refs") or ())), "doubtful": sorted(set(s.get("unsure") or ()))}
            a = s.get("action")
            if isinstance(a, dict) and a.get("item"):
                use = f"toolu_{name}_{seq[0]}"
                kind = a["item"].split("/", 1)[0]
                ev("claude.tool-use", {"tool_calls": [{"id": use, "name": f"mcp__actions__{a.get('tool') or 'act'}",
                                                       "input": {kind: a["item"]}}]})
                ev("claude.tool-result", {"tool_results": [{"tool_use_id": use, "error": False, "text": "ok"}]})
    return {"name": name, "source": "independent", "items": items, "events": evs, "labels": labels}


if __name__ == "__main__":
    # data/indep/c*.json (round 2) and data/indep2/k*.json (coding sessions, round 6): the first half of each dev
    out = [convert(p) for p in sorted((HERE / "data" / "indep").glob("c*.json"))]
    k = [convert(p) for p in sorted((HERE / "data" / "indep2").glob("k*.json"))]
    for s in k:
        s["source"] = "independent-code"
    for part, keep in (("dev", "123"), ("test", "456")):
        Path(sys.argv[1].replace(".json", f"-code-{part}.json")).write_text(
            json.dumps([s for s in k if s["name"][-1] in keep]))
    for part, keep in (("dev", "123"), ("test", "456")):
        Path(sys.argv[1].replace(".json", f"-{part}.json")).write_text(json.dumps([s for s in out if s["name"][-1] in keep]))
    print(f"{len(out)} sessions, {sum(len(s['labels']) for s in out)} texts")
