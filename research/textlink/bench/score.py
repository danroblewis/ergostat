"""The text-link bench's scoreboard: how well ergostat/chatlink says which items each text of a session is about, by
source of truth and by method, each reported apart.

Sources (README.md, *The bench*):

- (a) natural labels: an assistant's text written just before a tool call whose item is known by id (its arguments);
  the text is linked with every call hidden (``hide_calls``), and the call's item is the truth. One label a text:
  recall (the item among the links shown) and top-1 (the first link is it). Precision cannot be read from it (the
  text may be about other items too).
- (b) synthetic sessions with planted references (synth.py): every text's items.
- (c) live sessions of the examples, labelled by hand (labels/NAME.json): every text's items, doubtful ones apart.
- (d) the owner's corrections (recorded as events, ``ergostat.textlink.corrected``, from the transcript's margin:
  right, not this, undo; extract.py keeps them with a session's events): each corrected link set beside the method
  that made it (``chatlink.judged``). Precision: of the links he judged, those he said right; recall: of those he
  said right, those a method had given (one he added by hand is a miss). Scored apart, as every source is.

For (b) and (c), precision and recall are of (text, item) pairs at the shown threshold, a doubtful item neither a
hit nor a miss; the user's prompts (each lists its items by id) are scored apart from what the assistant and the owner
wrote. Each method is scored alone too (the others skipped), and the links' confidence is checked against how often a
link of that confidence is right (calibration).

    python3 score.py SESSIONS.json [...] [--least 0.5] [--json OUT]"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from ergostat.chatlink import BATCH, CORRECTED, Index, folded, judged, link_texts  # noqa: E402

METHODS = ("id", "alias", "protocol", "name", "field", "coref", "cue", "prior", "learned", "ai")
HERE = Path(__file__).resolve().parent


def load(paths: list[str]) -> list[dict]:
    out = []
    for p in paths:
        got = json.loads(Path(p).read_text())
        for s in got if isinstance(got, list) else [got]:
            lab = HERE / "labels" / (s["name"].split(":", 1)[0] + ".json")
            if str(s.get("source") or "").startswith("live") and lab.exists():
                s["labels"] = json.loads(lab.read_text()).get(s["name"], s.get("labels") or {})
            rel = Path(p).resolve()
            rel = rel.relative_to(HERE / "data") if rel.is_relative_to(HERE / "data") else Path(rel.name)
            cache = HERE / "data" / AI["dir"] / rel                    # (v2/live-cc1.json: its own answers)
            if cache.exists():
                links = json.loads(cache.read_text()).get("links") or {}
                s["ai"] = {tuple(k.rsplit("/", 2)[:1] + [k.rsplit("/", 2)[1], int(k.rsplit("/", 2)[2])]): v
                           for k, v in links.items()}
            out.append(s)
    return out


AI = {"on": False, "dir": "ai"}         # the narrow-AI linker's kept answers used (--ai), and where they are kept


def extra(s):
    return s.get("ai") if AI["on"] else None


def key(t) -> str:
    return f"{t.event}/{t.where}/{t.n}"


class Tally:
    def __init__(self):
        self.tp = self.fp = self.fn = 0
        self.texts = 0

    def add(self, pred: set, gold: set, doubt: set):
        pred, gold = pred - doubt, gold - doubt
        self.tp += len(pred & gold)
        self.fp += len(pred - gold)
        self.fn += len(gold - pred)
        self.texts += 1

    def row(self) -> dict:
        p = self.tp / (self.tp + self.fp) if self.tp + self.fp else None
        r = self.tp / (self.tp + self.fn) if self.tp + self.fn else None
        f = 2 * p * r / (p + r) if p and r else None
        return {"texts": self.texts, "tp": self.tp, "fp": self.fp, "fn": self.fn, "precision": p, "recall": r, "f1": f}


def unit_of(t, lab: dict) -> str:
    if t.role == "user":
        return "prompt"
    return t.role                               # assistant, thinking


def said_by_id(text: str, item: str) -> bool:
    """Whether a text names the item by its id or its key (issue/3, issue 3, #3): what is not, is the hard part."""
    low = text.casefold()
    if item.casefold() in low:
        return True
    kind, _, key = item.partition("/")
    if not key or "/" in key:
        return False
    return bool(re.search(rf"(?<![\w/])(?:{re.escape(kind.rsplit('.', 1)[-1])}s?\s*#?\s*|#){re.escape(key)}(?![\w/])", low))


def owner_span(t, lab: dict) -> tuple[int, int] | None:
    o = lab.get("owner")
    if not o:
        return None
    i = t.text.find(o["text"])
    return (i, i + len(o["text"])) if i >= 0 else None


def score_labelled(sessions: list[dict], least: float, skip=(), cases=None) -> dict:
    tallies: dict[str, Tally] = {}
    calib: dict[int, list[int]] = {}
    for s in sessions:
        if not s.get("labels"):
            continue
        texts = link_texts(s["events"], Index(s["items"]), skip=skip, extra=extra(s))
        acted_in: dict = {}
        for t in texts:
            acted_in.setdefault((s["name"], t.turn), set()).update(t.after, t.before)
        for t in texts:
            lab = s["labels"].get(key(t))
            if lab is None:
                continue
            gold, doubt = set(lab.get("items") or ()), set(lab.get("doubtful") or ())
            shown = [x for x in t.links if x["confidence"] >= least]
            pred = {x["item"] for x in shown}
            u = f"{s['source']}/{unit_of(t, lab)}"
            tallies.setdefault(u, Tally()).add(pred, gold, doubt)
            if t.role != "user":
                tallies.setdefault(f"{s['source']}/all", Tally()).add(pred, gold, doubt)
                named = {g for g in gold | pred if said_by_id(t.text, g)}
                tallies.setdefault(f"{s['source']}/hard:unnamed", Tally()).add(pred - named, gold - named, doubt)
                acted = acted_in.get((s["name"], t.turn), set())
                tallies.setdefault(f"{s['source']}/hard:not-acted", Tally()).add(pred - acted, gold - acted, doubt)
                if len(gold - doubt) >= 2:
                    tallies.setdefault(f"{s['source']}/hard:several", Tally()).add(pred, gold, doubt)
                if not gold - named - doubt and gold - doubt:
                    pass
                elif gold - doubt:
                    tallies.setdefault(f"{s['source']}/hard:no-id-text", Tally()).add(pred, gold, doubt) \
                        if not (gold & named) else None
                if not gold - doubt:
                    tallies.setdefault(f"{s['source']}/hard:about-none", Tally()).add(pred, gold, doubt)
                for x in t.links:
                    if x["item"] in doubt:
                        continue
                    calib.setdefault(min(9, int(x["confidence"] * 10)), []).append(int(x["item"] in gold))
                if cases is not None and (pred - doubt) != (gold - doubt):
                    cases.append({"session": s["name"], "text": t.text[:300], "role": t.role,
                                  "gold": sorted(gold), "doubt": sorted(doubt),
                                  "got": [(x["item"], x["method"], x["confidence"]) for x in t.links]})
            if t.role == "user" and not lab.get("owner") and not BATCH.match(t.text):   # (a person's own message)
                tallies.setdefault(f"{s['source']}/owner", Tally()).add(pred, gold, doubt)
                on = {g for g in gold | pred if said_by_id(t.text, g)}
                tallies.setdefault(f"{s['source']}/hard:owner-unnamed", Tally()).add(pred - on, gold - on, doubt)
                if cases is not None and (pred - doubt) != (gold - doubt):
                    cases.append({"session": s["name"], "text": t.text[:300], "role": "owner", "gold": sorted(gold),
                                  "got": sorted(pred)})
            sp = owner_span(t, lab) if t.role == "user" else None
            if sp:
                o = lab["owner"]
                opred = {x["item"] for x in t.links if any(sp[0] <= a < sp[1] and c >= least for a, _, c in x["spans"])
                         and not x["item"].startswith("ergostat.message/")}
                tallies.setdefault(f"{s['source']}/owner", Tally()).add(opred, set(o["items"]), set(o.get("doubtful") or ()))
                on = {g for g in set(o["items"]) | opred if said_by_id(o["text"], g)}
                tallies.setdefault(f"{s['source']}/hard:owner-unnamed", Tally()).add(opred - on, set(o["items"]) - on,
                                                                                    set(o.get("doubtful") or ()))
                if cases is not None and opred != set(o["items"]):
                    cases.append({"session": s["name"], "text": o["text"], "role": "owner", "gold": o["items"],
                                  "got": sorted(opred)})
    return {"tallies": {k: v.row() for k, v in sorted(tallies.items())},
            "calibration": {f"{b / 10:.1f}": {"n": len(v), "right": round(sum(v) / len(v), 3)}
                            for b, v in sorted(calib.items())}}


def score_natural(sessions: list[dict], least: float, skip=()) -> dict:
    """(a): each assistant text whose next tool calls name exactly one item, linked with the calls hidden."""
    by: dict[str, list] = {}
    for s in sessions:
        ix = Index(s["items"])
        seen = link_texts(s["events"], ix)                       # (to find which texts precede a call)
        hidden = {key(t): t for t in link_texts(s["events"], ix, hide_calls=True, skip=skip, extra=extra(s))}
        for t in seen:
            if t.role != "assistant" or len(t.after) != 1:
                continue
            h = hidden[key(t)]
            want = t.after[0]
            shown = [x for x in h.links if x["confidence"] >= least]
            r = by.setdefault(s["source"], [0, 0, 0, 0])
            r[0] += 1
            r[1] += int(want in {x["item"] for x in shown})
            r[2] += int(bool(shown) and shown[0]["item"] == want)
            r[3] += int(not shown)
    return {src: {"texts": n, "recall": hit / n if n else None, "top1": top / n if n else None,
                  "none_shown": none / n if n else None} for src, (n, hit, top, none) in sorted(by.items())}


def score_owner(sessions: list[dict], least: float, skip=()) -> dict:
    """(d): the owner's corrections in each session's events, each set beside what the linker said of that text (its
    corrections left out): ``{"all": row, "by_method": {method: row}}``, a row's ``right``, ``wrong``, ``added`` (said
    right, given by no method), ``precision`` and ``recall``."""
    rows: dict[str, list[int]] = {}
    for s in sessions:
        cevs = sorted((e for e in s["events"] if e.get("type") == CORRECTED), key=lambda e: e.get("seq") or 0)
        if not cevs:
            continue
        evs = [e for e in s["events"] if e.get("type") != CORRECTED]
        for j in judged(evs, Index(s["items"]), folded(cevs), least, skip=skip, extra=extra(s)):
            for m in ["all", *(j["methods"] or ([j["method"]] if j["method"] else []))]:
                r = rows.setdefault(m, [0, 0, 0])
                if j["method"] is None:
                    r[2] += j["says"] == "right"
                else:
                    r[0 if j["says"] == "right" else 1] += 1

    def row(right, wrong, added):
        return {"right": right, "wrong": wrong, "added": added,
                "precision": right / (right + wrong) if right + wrong else None,
                "recall": right / (right + added) if right + added else None}
    return {"all": row(*rows.get("all", [0, 0, 0])),
            "by_method": {m: row(*r) for m, r in sorted(rows.items()) if m != "all"}}


def fmt(x) -> str:
    return "-" if x is None else f"{x:.2f}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--least", type=float, default=0.5)
    ap.add_argument("--json")
    ap.add_argument("--cases", type=int, default=0, help="print this many wrong texts")
    ap.add_argument("--ai", action="store_true", help="with the narrow-AI linker's kept answers (data/ai/)")
    a = ap.parse_args()
    AI["on"] = a.ai
    sessions = load(a.files)
    cases: list = []
    whole = score_labelled(sessions, a.least, cases=cases)
    nat = score_natural(sessions, a.least)
    per = {}
    for m in METHODS:
        alone = tuple(x for x in METHODS if x != m)
        per[m] = {"labelled": score_labelled(sessions, a.least, skip=alone)["tallies"],
                  "natural": score_natural(sessions, a.least, skip=alone)}
    print(f"threshold {a.least}")
    own = score_owner(sessions, a.least)
    o = own["all"]
    print(f"\n(d) the owner's corrections: precision / recall (right, wrong, added): {fmt(o['precision'])} / "
          f"{fmt(o['recall'])} ({o['right']}, {o['wrong']}, {o['added']})" if o["right"] + o["wrong"] + o["added"]
          else "\n(d) the owner's corrections: none in these sessions")
    for m, r in own["by_method"].items():
        print(f"  {m:9} {fmt(r['precision'])} / {fmt(r['recall'])} ({r['right']}, {r['wrong']}, {r['added']})")
    print("\n(b)/(c) labelled texts: precision / recall / f1 (texts; pairs). hard: unnamed = items not said by id or key "
          "in the text (pairs), not-acted = items no call of the turn names, several = texts of 2+ items, no-id-text = "
          "texts naming none of their items by id, about-none = texts about no item (fp = false links)")
    for u, r in whole["tallies"].items():
        print(f"  {u:24} {fmt(r['precision'])} / {fmt(r['recall'])} / {fmt(r['f1'])}  ({r['texts']}; "
              f"tp {r['tp']} fp {r['fp']} fn {r['fn']})")
    print("\n(a) natural labels, calls hidden: recall / top-1 / none shown (texts)")
    for src, r in nat.items():
        print(f"  {src:24} {fmt(r['recall'])} / {fmt(r['top1'])} / {fmt(r['none_shown'])}  ({r['texts']})")
    print("\neach method alone: P/R of all assistant texts, of the unnamed items, of the owner's messages; natural recall")
    for m, r in per.items():
        cells = "  ".join(f"{u} {fmt(x['precision'])}/{fmt(x['recall'])}" for u, x in r["labelled"].items()
                          if u.split("/", 1)[1] in ("all", "hard:unnamed", "owner"))
        nats = "  ".join(f"{s[:4]} {fmt(x['recall'])}" for s, x in r["natural"].items())
        print(f"  {m:9} {cells}  | natural {nats}")
    print("\ncalibration (assistant and thinking links, all confidences): bucket n right")
    for b, r in whole["calibration"].items():
        print(f"  {b}  {r['n']:5}  {r['right']:.2f}")
    if a.cases:
        print("\nwrong texts")
        for c in cases[: a.cases]:
            print(json.dumps(c, ensure_ascii=False))
    if a.json:
        Path(a.json).write_text(json.dumps({"labelled": whole, "natural": nat, "methods": per,
                                            "cases": cases[:200]}, indent=1))


if __name__ == "__main__":
    main()
