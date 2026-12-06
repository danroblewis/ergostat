#!/usr/bin/env python3
"""Build scenario W1 ("the review week", really seven weeks) of the whole-job simulator from the fetched public data.

    python3 -I build_world.py DATA OUT [--seed 1] [--backlog all|none] [--persona-rate 0.25] [--canary 0.05]
                                       [--as-of 2026-12-06]

Writes, under OUT:
- plant/sections.jsonl   the document set at the plant revision, cut into sections (id, doc, title, line, text)
- plant/docs/*.md        the documents themselves (what the person has on disk)
- inbox/<ref>.md         every incoming text (a reviewer's comment, a coworker's request, the meeting's minutes);
                         the record carries only {ref, sha256}, never the text (references, not text)
- recording.jsonl        the world's events on the simulated calendar, for `ergostat run --replay`, written through
                         the engine's recorder (worksim/record.py: references and hashes only, canaries refused)
- oracle/truth.json      the answer key: each comment's real outcome (changed or not) and the sections the real merged
                         PRs changed; each request's answer; the canaries. The arm must never read this folder.

What is real: the comments (quicwg/base-drafts issues, their authors, their times, their follow-ups), the documents,
the meeting and its minutes, and the outcome (which PRs merged and what they changed). What is simulated: the calendar
is shifted to 2026, authors are aliased, coworker requests are scripted from templates with a seeded random stream,
and canaries are planted.
"""

import argparse
import hashlib
import json
import random
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from worksim.clock import Clock  # noqa: E402
from worksim.record import Recorder  # noqa: E402

BASE = "6c011b9efad2b5511d28f4bca2b6300505cc3af0"
T0_REAL = datetime(2020, 1, 13, 9, 0, tzinfo=timezone.utc)      # a Monday
T_END_REAL = datetime(2020, 2, 28, 18, 0, tzinfo=timezone.utc)  # the round's due date (a Friday)
MEETING_REAL = datetime(2020, 2, 6, 17, 0, tzinfo=timezone.utc)  # the interim's last day; minutes out at its end
FIX = re.compile(r"\b(fix(e[sd])?|close[sd]?|resolve[sd]?)\b[^#\n]{0,20}#(\d+)", re.I)


def shift(as_of: str) -> timedelta:
    """Whole weeks from 2020 to the last Monday at least 4 weeks before ``as_of`` (weekdays keep their names). Pinned,
    not the wall clock's today, so the same data, seed and knobs build the same world on any day."""
    target = datetime.fromisoformat(as_of).replace(tzinfo=timezone.utc) - timedelta(weeks=12)
    weeks = (target - T0_REAL).days // 7
    return timedelta(weeks=weeks)


def ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def sections(text: str, doc: str) -> list[dict]:
    """Cut a kramdown-rfc draft at its headings: [{id, doc, title, level, line, path, text}]."""
    out, fence, stack = [], False, []
    lines = text.split("\n")
    in_body = False
    for n, line in enumerate(lines, 1):
        if line.startswith("--- middle"):
            in_body = True
            continue
        if line.startswith("~~~") or line.startswith("```"):
            fence = not fence
        if not in_body or fence:
            continue
        m = re.match(r"^(#{1,6})\s+(.*?)\s*(\{#([^}]+)\})?\s*$", line)
        if m:
            level, title = len(m.group(1)), m.group(2).strip()
            anchor = m.group(4) or re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
            stack = stack[:level - 1] + [title]
            out.append({"id": f"{doc}#{anchor}", "doc": doc, "title": title, "level": level, "line": n,
                        "path": " > ".join(stack), "text": ""})
        elif out:
            out[-1]["text"] += line + "\n"
    return out


def heading_at(text: str, line_no: int) -> str | None:
    """The title of the deepest heading above a line of a draft."""
    best = None
    for n, line in enumerate(text.split("\n")[:line_no], 1):
        m = re.match(r"^#{1,6}\s+(.*?)\s*(\{#[^}]+\})?\s*$", line)
        if m:
            best = m.group(1).strip()
    return best


def touched_lines(patch: str) -> list[int]:
    """Old-file line numbers a patch removes or inserts after."""
    out, old = [], 0
    for line in patch.split("\n"):
        m = re.match(r"^@@ -(\d+)(?:,\d+)? \+\d+(?:,\d+)? @@", line)
        if m:
            old = int(m.group(1))
            continue
        if line.startswith("-"):
            out.append(old)
            old += 1
        elif line.startswith("+"):
            out.append(max(old - 1, 1))
        else:
            old += 1
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("data")
    ap.add_argument("out")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--backlog", choices=["all", "none"], default="all",
                    help="carried-over comments (opened before the window) arrive at t0: he starts behind")
    ap.add_argument("--persona-rate", type=float, default=0.25, help="coworker requests per working hour, all personas")
    ap.add_argument("--canary", type=float, default=0.05, help="share of inbox texts carrying a canary")
    ap.add_argument("--compress", type=float, default=60.0,
                    help="calendar seconds per replay second: 60 makes a working hour one simulated minute")
    ap.add_argument("--as-of", default="2026-12-06", help="the day the calendar is shifted against (pinned)")
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    data, out = Path(a.data).resolve(), Path(a.out).resolve()
    for d in ("plant/docs", "inbox", "oracle"):
        (out / d).mkdir(parents=True, exist_ok=True)
    dt = shift(a.as_of)

    base, K = (T0_REAL + dt).timestamp(), a.compress
    clock = Clock(base)            # the engine's one clock: zero at the window's first Monday, compressed K times

    def sim(t: datetime) -> float:
        return clock.at((t - T0_REAL).total_seconds() / K)

    # --- the plant: the document set at BASE
    plant, by_title = [], {}
    for f in sorted((data / "whole-quic-drafts" / BASE).glob("*.md")):
        doc = f.stem.replace("draft-ietf-quic-", "")
        text = f.read_text()
        (out / "plant/docs" / f"{doc}.md").write_text(text)
        for s in sections(text, doc):
            plant.append(s)
            by_title.setdefault((doc, s["title"].lower()), s["id"])
    with open(out / "plant/sections.jsonl", "w") as fh:
        for s in plant:
            fh.write(json.dumps(s) + "\n")

    # --- the PRs: which plant sections each changed
    prs = {}
    for f in (data / "whole-quic-prs").glob("pr-*.json"):
        p = json.loads(f.read_text())
        secs, unmapped = set(), 0
        for x in p["files"]:
            m = re.match(r"draft-ietf-quic-(\w+)\.md$", x["filename"])
            if not m or not x["patch"]:
                continue
            doc = m.group(1)
            src = data / "whole-quic-drafts" / p["base_sha"] / x["filename"]
            if not src.exists():
                continue
            text = src.read_text()
            for ln in touched_lines(x["patch"]):
                t = heading_at(text, ln)
                sid = by_title.get((doc, (t or "").lower()))
                if sid:
                    secs.add(sid)
                else:
                    unmapped += 1
        prs[p["number"]] = {"merged_at": p["merged_at"], "sections": sorted(secs), "unmapped_lines": unmapped,
                            "title": p["title"], "body": p["body"] or ""}

    # --- the comments (issues) and their real outcome
    issues = json.loads((data / "whole-quic-issues" / "issues.json").read_text())
    alias, events, truth = {}, [], {"comments": {}, "requests": {}, "canaries": [], "meeting": {}}

    def who(login: str) -> str:
        if login not in alias:
            alias[login] = f"reviewer-{len(alias) + 1:02d}"
        return alias[login]

    def inbox(ref: str, text: str) -> dict:
        if rnd.random() < a.canary:
            c = f"CANARY-{rnd.getrandbits(48):012x}"
            text += f"\n\n(internal marker {c})\n"
            truth["canaries"].append(c)
        (out / "inbox" / f"{ref.replace('/', '-')}.md").write_text(text)
        return {"ref": ref, "sha256": sha(text)}

    t0, t_end = sim(T0_REAL), sim(T_END_REAL)
    for i in issues:
        n = i["number"]
        created = ts(i["createdAt"])
        closed_by = []
        for t in i["timelineItems"]["nodes"]:
            if t["__typename"] == "ClosedEvent" and (t.get("closer") or {}).get("__typename") == "PullRequest":
                closed_by.append(t["closer"]["number"])
            if t["__typename"] == "CrossReferencedEvent" and (t.get("source") or {}).get("merged"):
                pn = t["source"]["number"]
                pr = prs.get(pn)
                if pr and any(int(m.group(3)) == n for m in FIX.finditer(pr["title"] + " " + pr["body"])):
                    closed_by.append(pn)
        closed_by = sorted({p for p in closed_by if p in prs and prs[p]["merged_at"]
                            and ts(prs[p]["merged_at"]) > created})
        secs = sorted({s for p in closed_by for s in prs[p]["sections"]})
        labels = [x["name"] for x in i["labels"]["nodes"]]
        truth["comments"][f"comment/{n}"] = {
            "outcome": "changed" if closed_by else ("no-change" if i["closedAt"] else "open"),
            "prs": closed_by, "sections": secs, "broad": len(secs) > 6,
            "docs": sorted({s.split("#")[0] for s in secs}),
            "closed_at": sim(ts(i["closedAt"])) if i["closedAt"] else None,
            "labels": labels, "carried": created < T0_REAL}
        if created < T0_REAL and a.backlog == "none":
            continue
        at = max(sim(created), t0)
        ref = inbox(f"comment/{n}", f"# {i['title']}\n\n{i['body'] or ''}")
        events.append({"at": at, "event": "comment.received", "source": "reviewers", "item": f"comment/{n}",
                       "data": {**ref, "reviewer": who((i['author'] or {}).get('login', 'ghost')),
                                "carried": created < T0_REAL}})
        for k, c in enumerate(i["comments"]["nodes"]):
            ct = sim(ts(c["createdAt"]))
            if at < ct <= t_end:
                r = inbox(f"comment/{n}/r{k + 1}", c["body"] or "")
                events.append({"at": ct, "event": "comment.replied", "source": "reviewers",
                               "item": f"comment/{n}", "data": {**r, "reviewer": who((c['author'] or {}).get('login', 'ghost'))}})

    # --- the meeting: the real minutes, released at the end of the interim
    minutes = (data / "whole-quic-minutes" / "interim-20-02-minutes.md").read_text()
    ref = inbox("meeting/interim-20-02", minutes)
    events.append({"at": sim(MEETING_REAL), "event": "meeting.held", "source": "calendar",
                   "item": "meeting/interim-20-02", "data": {**ref, "title": "design interim, 3 days"}})
    discussed = sorted({int(x) for x in re.findall(r"^#+\s*\[?\\?#(\d{3,5})", minutes, re.M)})
    truth["meeting"] = {f"comment/{n}": truth["comments"].get(f"comment/{n}", {}).get("outcome") for n in discussed}

    # --- coworkers (scripted personas; templates, a seeded random stream; no AI)
    answerable = [c for c, v in truth["comments"].items() if v["outcome"] == "changed" and v["sections"]]
    titles = {f"comment/{i['number']}": i["title"] for i in issues}
    personas = [
        ("pm", 0.3, "status", "Quick one: how many review comments are still open, and will we make {due}?"),
        ("eng", 0.5, "where", "Where in the docs do we cover this: \"{title}\"? I need the section to cite."),
        ("lead", 0.2, "review", "Can you look at my change before Thursday? It touches {doc}. (ref {ref})"),
    ]
    t, k = T0_REAL, 0
    while t < T_END_REAL:
        if t.weekday() < 5 and 9 <= t.hour < 17 and rnd.random() < a.persona_rate:
            name, _, kind, tmpl = rnd.choices(personas, weights=[p[1] for p in personas])[0]
            k += 1
            rid = f"request/{k}"
            if kind == "where":
                c = rnd.choice(answerable)
                text, ans = tmpl.format(title=titles[c]), {"sections": truth["comments"][c]["sections"], "about": c}
            elif kind == "status":
                text, ans = tmpl.format(due=(T_END_REAL + dt).strftime("%a %d %b")), {"kind": "status"}
            else:
                doc = rnd.choice(["transport", "recovery", "tls", "http"])
                text, ans = tmpl.format(doc=doc, ref=f"change-{k}"), {"kind": "review", "due_hours": 48}
            r = inbox(rid, text)
            events.append({"at": sim(t) + rnd.randint(0, 3599) / K, "event": "request.received", "source": f"coworker-{name}",
                           "item": rid, "data": {**r, "from": name, "kind": kind}})
            truth["requests"][rid] = {"kind": kind, **ans}
        t += timedelta(hours=1)

    events.append({"at": t_end, "event": "round.due", "source": "calendar", "item": "round/1",
                   "data": {"title": "comment round 1 due"}})
    events.sort(key=lambda e: e["at"])
    (out / "recording.jsonl").unlink(missing_ok=True)
    rec = Recorder(str(out), canaries=truth["canaries"])
    for e in events:
        rec.emit(e["event"], e.get("item"), e["data"], source=e["source"], at=e["at"])
    (out / "calendar.json").write_text(json.dumps({"t0": base, "compress": K, "due": t_end}))
    truth["calendar"] = {"t0": t0, "t_end": t_end, "shift_days": dt.days, "seed": a.seed, "knobs": vars(a)}
    truth["prs"] = {str(k): {kk: v[kk] for kk in ("sections", "unmapped_lines", "merged_at")} for k, v in prs.items()}
    (out / "oracle" / "truth.json").write_text(json.dumps(truth, indent=1))
    c = truth["comments"]
    print(f"plant sections {len(plant)}; comments {len(c)} "
          f"(changed {sum(v['outcome'] == 'changed' for v in c.values())}, "
          f"with sections {sum(bool(v['sections']) for v in c.values())}, "
          f"no-change {sum(v['outcome'] == 'no-change' for v in c.values())}, "
          f"open {sum(v['outcome'] == 'open' for v in c.values())}); requests {len(truth['requests'])}; "
          f"meeting discussed {len(discussed)}; canaries {len(truth['canaries'])}; events {len(events)}")


if __name__ == "__main__":
    main()
