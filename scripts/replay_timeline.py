#!/usr/bin/env python3
"""What modelling found and wrote, and when, in minutes from the first event of the world's record: a replay's (ergostat
run --replay) or a live run's, so the two can be set side by side (docs/DEVELOPMENT.md, *Replaying a recording*).

    ERGOSTAT_HOME=... python scripts/replay_timeline.py -C DIR [--source farm-feed] [--json]

Each line: the minute, then what happened: a materialization drafted (``ergostat.candidate.*``), a structure found,
proposed, unexpressed (``ergostat.structure.*``), a model change made, tested, passed, failed, accepted (written) or
turned down (``ergostat.model-change.*``). The summary at the end: the first minute each milestone was reached."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys

SHOWN = ("ergostat.candidate.written", "ergostat.structure.", "ergostat.model-change.")
SKIP = ("ergostat.model-change.checked",)


def events(root: str) -> list[dict]:
    out = subprocess.run([sys.executable, "-m", "ergostat", "-C", root, "event", "--json", "-n", "100000000",
                          "--since", "36500d", "--runs"], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def timeline(evs: list[dict], source: str | None = None) -> dict:
    world = [e for e in evs if (e.get("source") == source if source else e.get("source") not in (None, "ergostat"))]
    t0 = min(e["time"] for e in (world or evs))
    changes: dict[str, str] = {}                 # model change → what it is
    kinds: dict[str, str] = {}                   # structure → what it is (stocks, loop, ...)
    rows, firsts = [], {}

    def first(name, t):
        firsts.setdefault(name, round((t - t0) / 60, 1))

    for e in sorted(evs, key=lambda e: (e["time"], e.get("seq") or 0)):
        t, d = e["type"], e.get("data") or {}
        if not t.startswith(SHOWN) or t in SKIP:
            continue
        m = round((e["time"] - t0) / 60, 1)
        if t.startswith("ergostat.structure."):
            what = d.get("what") or kinds.get(e.get("item")) or "?"
            kinds[e.get("item")] = what
            if d.get("change"):
                changes[d["change"]] = what
            rows.append((m, t.rsplit(".", 1)[1], f"{what}: {d.get('says') or ''}", d.get("why") or ""))
            if t.endswith(".found"):
                first(f"{what} found", e["time"])
            if t.endswith(".proposed"):
                first(f"{what} proposed", e["time"])
        elif t == "ergostat.candidate.written":
            rows.append((m, "written", f"materialization {d.get('name') or e.get('item')}", ""))
        else:
            state = t.rsplit(".", 1)[1]
            title = d.get("title") or changes.get(e.get("item") or "", "")
            if state == "made":
                changes.setdefault(e["item"], title)
            what = changes.get(e.get("item") or "", title)
            verdict = d.get("verdict") if isinstance(d.get("verdict"), dict) else {}
            rows.append((m, f"change {state}", str(what)[:80], str(verdict.get("why") or d.get("why") or "")[:160]))
            if state == "accepted":
                kind = "materialization" if "materialization" in str(what) and "stocks" not in str(what) else str(what)
                first(f"{kind} written", e["time"])
                if "stocks" in str(what):
                    firsts["stocks written"] = firsts.get("stocks written", 0) + 1
    return {"t0": t0, "rows": rows, "firsts": firsts, "minutes": round((max(e["time"] for e in evs) - t0) / 60, 1)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-C", dest="root", default=".")
    ap.add_argument("--source", help="the world's source (its first event is minute 0; default: any but ergostat)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    got = timeline(events(a.root), a.source)
    if a.json:
        print(json.dumps(got, indent=1))
        return 0
    for m, state, what, why in got["rows"]:
        print(f"{m:6.1f}  {state:<20} {what}" + (f"  ({why})" if why else ""))
    print(f"\n{got['minutes']} minutes of record. Firsts (minute):")
    for k, v in got["firsts"].items():
        print(f"  {k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
