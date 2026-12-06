"""A live run's sessions given their hand labels (labels/hand.json): each text's label found by its event's id, each
prompt labelled with the items it lists and the owner's messages in it (and what each message means, by hand).

    python3 build.py data/live-agent1.json RUN"""

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OWNER = re.compile(r"^- (ergostat\.message/\S+) from owner at \S+: (.*)$", re.M)


def protocol_items(text: str) -> set:
    out = set()
    for line in text.splitlines():
        try:
            obj = json.loads(line) if line.strip().startswith("{") else None
        except ValueError:
            obj = None
        if isinstance(obj, dict):
            for k in ("status", "ask", "answer", "claim"):
                v = obj.get(k)
                if isinstance(v, dict):
                    for f in ("item", "message"):
                        if isinstance(v.get(f), str) and "/" in v[f]:
                            out.add(v[f])
    return out


def build(sessions: list[dict], run: str) -> list[dict]:
    hand = json.loads((HERE / "labels" / "hand.json").read_text()).get(run) or {}
    owner = hand.get("owner") or {}
    for s in sessions:
        labels = {}
        for e in s["events"]:
            for n, m in enumerate((e.get("data") or {}).get("messages") or ()):
                if m.get("meta"):
                    continue
                k = f"{e['id']}/messages/{n}"
                if m.get("role") == "user":
                    t = m["text"]
                    listed = re.findall(r"^- (\S+/\S+) \[", t, re.M)
                    lab = {"items": sorted(set(listed)), "doubtful": [], "auto": True}
                    for mid, words in OWNER.findall(t):
                        lab["items"] = sorted(set(lab["items"]) | {mid})
                        if mid in owner:
                            lab["owner"] = {"text": words, "items": owner[mid]["items"],
                                            "doubtful": owner[mid].get("doubtful", [])}
                    labels[k] = lab
                elif e["id"][:8] in hand:
                    h = hand[e["id"][:8]]
                    got = set(h["items"])
                    if h.get("protocol"):
                        got |= protocol_items(m.get("text") or "")
                    doubt = set(h.get("doubtful", [])) - got
                    labels[k] = {"items": sorted(got), "doubtful": sorted(doubt)}
            for n, m in enumerate((e.get("data") or {}).get("thinking") or ()):
                h = hand.get(f"{e['id'][:8]}/thinking/{n}")
                if h:
                    labels[f"{e['id']}/thinking/{n}"] = {"items": h["items"], "doubtful": h.get("doubtful", [])}
        missing = [e["id"][:8] for e in s["events"] for m in (e.get("data") or {}).get("messages") or ()
                   if m.get("role") == "assistant" and e["id"][:8] not in hand]
        if missing:
            print(f"{s['name']}: no hand label for {missing}", file=sys.stderr)
        s["labels"] = labels
    return sessions


if __name__ == "__main__":
    path, run = sys.argv[1], sys.argv[2]
    got = build(json.loads(Path(path).read_text()), run)
    Path(path).write_text(json.dumps(got, indent=0))
    print(f"{sum(len(s['labels']) for s in got)} texts labelled")
