"""The scoreboard: every source of truth, one row each, scored at the shown threshold (score.py's measures).

    python3 board.py [--least 0.5] [--skip METHOD,...]

Rows: dev sets (what rounds were tuned on) and held-out sets (looked at only through this board), apart."""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import score as S  # noqa: E402
from score import load, score_labelled, score_natural, score_owner  # noqa: E402

SETS = [  # (name, files, held out)
    ("synthetic (mine)", ["synth-dev.json"], False),
    ("synthetic (mine), seed 2", ["synth-test.json"], True),
    ("hard synthetic (mine)", ["hard-dev.json"], False),
    ("hard synthetic (mine), seed 12", ["hard-test.json"], True),
    ("independent c1-c3", ["indep-dev.json"], False),
    ("independent c4-c6", ["indep-test.json"], True),
    ("independent coding k1-k3", ["indep-code-dev.json"], False),
    ("independent coding k4-k6", ["indep-code-test.json"], True),
    ("live: protocol prompt", ["live-agent1.json", "live-agent2.json", "live-desk1.json", "live-qc1.json"], False),
    ("live: protocol prompt", ["live-agent3.json", "live-desk2.json"], True),
    ("live: prose prompt (round 2)", ["live-agent4.json", "live-desk3.json"], True),
    ("live: prose prompt (round 4)", ["live-agent5.json"], True),
    ("live: Claude Code coding (round 9)", ["live-d1.json", "live-d2.json"], False),
    ("live: Claude Code coding (round 9)", ["live-cc1.json", "live-cc2.json", "live-cc3.json", "live-cc4.json"], True),
    ("live: Claude Code coding (round 10)", ["live-cc5.json", "live-cc6.json"], True),
    ("live coding, Bash files as items", ["v2/live-d1.json", "v2/live-d2.json"], False),
    ("live coding, Bash files as items", ["v2/live-cc1.json", "v2/live-cc2.json", "v2/live-cc3.json",
                                          "v2/live-cc4.json", "v2/live-cc5.json", "v2/live-cc6.json"], True),
]


def cell(r, k):
    v = r.get(k) if r else None
    return "-" if v is None else f"{v:.2f}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--least", type=float, default=0.5)
    ap.add_argument("--skip", default="")
    ap.add_argument("--json")
    ap.add_argument("--ai", action="store_true", help="with the narrow-AI linker's kept answers (data/ai/)")
    ap.add_argument("--ai-only", action="store_true", help="the narrow-AI linker alone")
    ap.add_argument("--ai-dir", default="ai", help="the folder under data/ its answers are read from")
    ap.add_argument("--ai-conf", type=float, help="the AI's links' confidence (ai.CONFIDENCE), to choose it on dev")
    a = ap.parse_args()
    if a.ai_conf is not None:
        from ergostat.chatlink import ai
        ai.CONFIDENCE = a.ai_conf
    S.AI["on"] = a.ai or a.ai_only
    S.AI["dir"] = a.ai_dir
    if a.ai_only:
        a.skip = ",".join(m for m in S.METHODS if m != "ai")
    skip = tuple(x for x in a.skip.split(",") if x)
    rows = []
    print(f"{'set':34} {'held':4} | {'texts':>5} {'P':>5} {'R':>5} | {'unnamed n':>9} {'P':>5} {'R':>5} | "
          f"{'owner n':>7} {'R':>5} | {'nat n':>5} {'R':>5} {'top1':>5} | {'none n':>6} {'false':>5}")
    for name, files, held in SETS:
        paths = [str(HERE / "data" / f) for f in files]
        if not all(Path(p).exists() for p in paths):
            continue
        if (a.ai or a.ai_only) and not all((HERE / "data" / a.ai_dir / f).exists() for f in files):
            continue
        ss = load(paths)
        t = score_labelled(ss, a.least, skip=skip)["tallies"]
        nat = score_natural(ss, a.least, skip=skip)
        src = ss[0]["source"]
        al, un, ow = t.get(f"{src}/all"), t.get(f"{src}/hard:unnamed"), t.get(f"{src}/owner")
        no = t.get(f"{src}/hard:about-none")
        n = nat.get(src) or {}
        un_n = (un["tp"] + un["fn"]) if un else 0
        ow_n = (ow["tp"] + ow["fn"]) if ow else 0
        row = {"set": name, "held": held, "all": al, "unnamed": un, "owner": ow, "natural": n, "none": no}
        rows.append(row)
        print(f"{name:34} {'yes' if held else '':4} | {al['texts'] if al else 0:5} {cell(al, 'precision'):>5} "
              f"{cell(al, 'recall'):>5} | {un_n:9} {cell(un, 'precision'):>5} {cell(un, 'recall'):>5} | "
              f"{ow_n:7} {cell(ow, 'recall'):>5} | {n.get('texts', 0):5} {cell(n, 'recall'):>5} {cell(n, 'top1'):>5} | "
              f"{no['texts'] if no else 0:6} {(no['fp'] / no['texts']) if no and no['texts'] else 0:5.2f}")
    every = [str(HERE / "data" / f) for f in dict.fromkeys(f for _, fs, _ in SETS for f in fs) if (HERE / "data" / f).exists()]
    o = score_owner(load(every), a.least, skip=skip)["all"]                 # (d): every set's corrections, together
    print(f"(d) the owner's corrections: P {cell(o, 'precision')} R {cell(o, 'recall')} (right {o['right']}, wrong "
          f"{o['wrong']}, added {o['added']})" if o["right"] + o["wrong"] + o["added"] else
          "(d) the owner's corrections: none recorded in the bench's data yet (extract.py keeps them)")
    if a.json:
        Path(a.json).write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
