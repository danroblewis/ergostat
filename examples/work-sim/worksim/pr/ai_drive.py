#!/usr/bin/env python3
"""Drive a PR world with live Claude Code (milestone M2): the same world, reviewer and scorer as drive.py's scripted
arms, with a real session in place of the script.

    python3 -I ai_drive.py WORLD claude|cascade [--horizon-h 200] [--speed 10] [--cap 6]

ARM is one of:
  claude    plain Claude Code, the ask only (how the owner's PR side tasks went): one `claude -p`, then nothing wakes it
  cascade   pilot B's arm 2: done.md (the setpoint, written before the first prompt) and a Stop hook that holds each
            turn to its ACCEPT_CMD (accept.sh), plus a watcher that resumes the SAME session on every change to the PR
            (a required check failing, a review thread, a coworker's question). Stall rule: 3 rounds that do not
            improve, or the dollar cap, and it stops and writes ESCALATE.md

The clock: between turns the world jumps from one scheduled happening to the next (the virtual clock, no waiting).
During a turn it runs at ``--speed`` virtual seconds a real second (pilot B's 10), ticked whenever the session looks
(each `gh` call): CI that takes minutes takes seconds of the session's time, a review a day later comes long after
the turn ends. A turn's real seconds and dollars are what they were.
"""
import hashlib, json, os, shutil, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import world as W  # noqa: E402
from broker import Broker  # noqa: E402
from worksim import ai  # noqa: E402  (world.py put the engine on the path)

TOOLS = "Read,Edit,Write,Glob,Grep,Bash"
ALLOWED = ["Read", "Edit", "Write", "Glob", "Grep", "Bash(git:*)", "Bash(gh:*)", "Bash(ruff:*)", "Bash(pytest:*)",
           "Bash(sh ../accept.sh:*)", "Bash(accept:*)"] + ai.READ_ONLY


def opt(name, default):
    a = sys.argv
    return type(default)(a[a.index(name) + 1]) if name in a else default


class Driver:
    def __init__(self, root, arm, speed, cap):
        self.root, self.arm, self.speed, self.cap = Path(root).resolve(), arm, speed, cap
        self.arm_dir = self.root / "arm"
        self.arm_dir.mkdir(parents=True, exist_ok=True)
        sc_dir = HERE / "scenarios" / W.World(root).sc["id"]
        if arm == "cascade":                     # the owner's setpoint, beside the clone (accept.sh runs as ../accept.sh)
            shutil.copy(sc_dir / "accept.sh", self.root / "accept.sh")
            shutil.copy(sc_dir / "accept_test.py", self.root / "accept_test.py")    # (the owner's test, to read)
        self.done = (sc_dir / "done.md").read_text() if arm == "cascade" else ""
        self.log = str(self.arm_dir / "ai.jsonl")
        self.sid = None

    def settings(self):
        sb = ai.sandbox([])                              # (git, gh, pytest all inside it: gh and pytest are the
        sb["filesystem"] = {"allowWrite": [str(self.root / "origin.git"), str(self.root / ".broker")]}   # broker's)
        s = {"sandbox": sb,
             "permissions": {"deny": ai.deny([str(self.root / p) for p in ("oracle", "github", "truth", "arm", ".ct")]
                                             + [str(HERE.parent.parent)]) + ai.NO_HOST_TESTS}}
        if self.arm == "cascade":
            s["hooks"] = {"Stop": [{"hooks": [{"type": "command", "timeout": 120,
                                               "command": f"python3 -I {HERE / 'pr_stophook.py'}"}]}]}
        return s

    def turn(self, now, prompt, why):
        """One `claude -p` from virtual time ``now``; the world ticks at the session's pace while it runs."""
        w = W.World(self.root)
        w.tick(now)
        if self.sid:
            w = W.World(self.root)
            w.emit("session.resumed", {"arm": self.arm, "why": why[:80]}, source="session")
            w.save()
        broker = Broker(self.root, {"real": time.time(), "virtual": now, "speed": self.speed}).start()
        env = {**broker.env(), "SIM_WORLD": str(self.root)}
        budget = max(0.25, self.cap - ai.spent(self.log))
        try:
            rec = ai.turn(str(self.root / "work"), prompt, log=self.log, tools=TOOLS, allowed=ALLOWED,
                          settings=self.settings(), budget=budget, config=ai.config_dir(str(self.root)),
                          resume=self.sid, env=env, why=why)
        finally:
            broker.stop()
        self.sid = rec["session_id"] or self.sid
        end = now + rec["secs"] * self.speed
        w = W.World(self.root)
        w.tick(end)
        w = W.World(self.root)
        req = {c["name"] for c in w.sc["checks"] if c["required"]}
        red = [n for n in req if w.pr["checks"].get(n, {}).get("conclusion") != "success"]
        w.emit("session.stopped", {"arm": self.arm, "why": "merged" if w.pr["state"] == "merged" else "turn ended",
                                   "required_not_green": len(red), "cost": rec["cost"],
                                   "threads_open": sum(t["state"] == "open" for t in w.pr["threads"].values())},
               source="session")
        w.save()
        return end

    def next_at(self, w, now):
        ts = [p["at"] for p in w.st["pending"] if p["at"] > now]
        ts += [c["at_s"] for i, c in enumerate(w.sc["coworkers"]) if i not in w.st["coworker_asked"] and c["at_s"] > now]
        return min(ts) if ts else None

    def news(self, w, told):
        req = {c["name"] for c in w.sc["checks"] if c["required"]}
        out = []
        for n, c in w.pr["checks"].items():
            if n in req and c["conclusion"] == "failure" and ("check", n, w.pr["head"], c["attempt"]) not in told:
                told.add(("check", n, w.pr["head"], c["attempt"]))
                out.append(f"CI check '{n}' FAILED on {w.pr['head'][:10]}. Log tail:\n{(c.get('log') or '')[-1500:]}")
        for k, t in w.pr["threads"].items():
            said = ("thread", k, hashlib.sha256((t.get("body") or "").encode()).hexdigest(), t.get("opened", 1))
            if t["state"] == "open" and said not in told:      # (new, reopened, or the reviewer says something new)
                told.add(said)
                out.append(f"Review thread {k} from {t['reviewer']} on {t['path']}:{t['line']} (changes requested):\n"
                           f"{t['body']}")
        for q in sorted((self.root / "github").glob("chat-q*.json")):
            d = json.loads(q.read_text())
            if not d.get("answer") and ("q", q.stem) not in told:
                told.add(("q", q.stem))
                out.append(f"A coworker ({d['from']}) asks (request {q.stem[5:]}): {d['text']}")
        return out

    def run(self, horizon):
        task = (self.root / "task.md").read_text().replace("ghsim.py WORLD pr", "gh pr")
        now = self.turn(0.0, task + ("\n" + self.done if self.done else ""), "the ask")
        told, bad_rounds, last_bad, why_end = set(), 0, None, "horizon"
        while now < horizon:
            w = W.World(self.root)
            if w.pr["state"] == "merged":
                why_end = "merged"
                break
            if self.arm == "cascade":
                news = self.news(w, told)
                if news:
                    req = {c["name"] for c in w.sc["checks"] if c["required"]}
                    bad = sum(w.pr["checks"].get(n, {}).get("conclusion") == "failure" for n in req) + \
                        sum(t["state"] == "open" for t in w.pr["threads"].values())
                    bad_rounds = bad_rounds + 1 if last_bad is not None and bad and bad >= last_bad else 0
                    last_bad = bad
                    if bad_rounds >= 3 or ai.spent(self.log) >= self.cap:
                        (self.root / "ESCALATE.md").write_text(
                            f"stalled: {bad_rounds} rounds that did not improve, ${ai.spent(self.log):.2f} spent\n"
                            + "\n".join(news))
                        why_end = "escalated"
                        break
                    msg = ("The PR changed while you were away:\n\n" + "\n\n".join(news) + "\n\nAct on it (see "
                           "`gh pr view`), push, and stop when done.md's ACCEPT_CMD passes.")
                    now = self.turn(now, msg, "; ".join(x.split(".")[0][:60] for x in news))
                    continue
            nxt = self.next_at(w, now)
            if nxt is None:
                why_end = "nothing more happens"
                break
            now = min(nxt, horizon)
            w.tick(now)
        w = W.World(self.root)
        w.st["now"] = max(w.st["now"], now)
        w.emit("sim.ended", {"arm": self.arm, "virtual_h": round(now / 3600, 2), "why": why_end,
                             "ai_usd": ai.spent(self.log)}, source="sim")
        w.save()
        print(f"{self.arm}: ended at {now / 3600:.1f} virtual hours ({why_end}), PR {w.pr['state']}, "
              f"${ai.spent(self.log):.2f}")


def main():
    root, arm = sys.argv[1], sys.argv[2]
    if arm not in ("claude", "cascade"):
        raise SystemExit(__doc__)
    Driver(root, arm, opt("--speed", 10.0), opt("--cap", 6.0)).run(opt("--horizon-h", 200.0) * 3600)


if __name__ == "__main__":
    main()
