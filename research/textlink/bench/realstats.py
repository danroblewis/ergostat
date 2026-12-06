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
sys.path.insert(0, str(Path(__file__).resolve().parent))

def session(path: Path, n: int) -> tuple[list, list]:
    """The transcript as ergostat records it (cc.py): its events, and as items the objects its calls were on."""
    from cc import session as cc_session
    s = cc_session(path, f"r{n}")
    return s["events"], s["items"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--most", type=int, default=300)
    ap.add_argument("--subagents", action="store_true", help="subagents' transcripts, not the sessions'")
    ap.add_argument("--skip", default="", help="leave out project folders whose name holds this (the bench's own runs)")
    a = ap.parse_args()
    pattern = "*/*/subagents/*.jsonl" if a.subagents else "*/*.jsonl"
    paths = sorted((p for p in Path(a.root).glob(pattern) if not a.skip or a.skip not in str(p)),
                   key=lambda p: p.stat().st_mtime, reverse=True)[: a.most]
    n = hit = top = sessions = texts = 0
    by: dict = {}
    kinds: dict = {}            # the kind of the one item a call after the text is on: [texts, found]
    linked = after_call = after_hit = 0
    seen_before = {True: [0, 0], False: [0, 0]}     # (the call's item met before the text, or new): [texts, found]
    for k, p in enumerate(paths):
        try:
            evs, items = session(p, k)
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
            linked += any(x["confidence"] >= 0.5 for x in t.links)
            if t.just and not t.after:              # (a text written straight after a call, before the next)
                after_call += 1
                after_hit += bool({x["item"] for x in t.links if x["confidence"] >= 0.5} & set(t.just))
            if len(t.after) != 1:
                continue
            h = hidden[(t.event, t.where, t.n)]
            got = [x for x in h.links if x["confidence"] >= 0.5]
            n += 1
            ok = t.after[0] in {x["item"] for x in got}
            hit += ok
            kk = kinds.setdefault(t.after[0].split("/", 1)[0], [0, 0])
            kk[0] += 1
            kk[1] += ok
            old_ = any(t.after[0] in its for _, _, its in h.history)   # (its item met in an earlier call)
            seen_before[old_][0] += 1
            seen_before[old_][1] += ok
            top += bool(got) and got[0]["item"] == t.after[0]
            for x in got:
                if x["item"] == t.after[0]:
                    by[x["method"]] = by.get(x["method"], 0) + 1
    print(json.dumps({"sessions": sessions, "assistant_texts": texts, "texts_before_one_file_call": n,
                      "recall": round(hit / n, 3) if n else None, "top1": round(top / n, 3) if n else None,
                      "found_by": by, "by_kind": kinds, "texts_linked_calls_shown": linked,
                      "texts_after_a_call": after_call, "of_those_linked_to_that_call": after_hit,
                      "item_met_before": seen_before[True], "item_new": seen_before[False]}))


if __name__ == "__main__":
    main()
