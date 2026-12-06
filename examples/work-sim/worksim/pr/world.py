#!/usr/bin/env python3
"""The simulated workplace around one PR: a local git remote standing in for GitHub, CI checks with real durations
and real noise, a reviewer who replays a real review, a coworker who interrupts. A discrete-event world on a virtual
clock (seconds since the task was handed over).

    python3 -I world.py WORLD tick NOW          # process everything due by virtual time NOW (and any new push)
    python3 -I world.py WORLD run --speed 60    # live: tick on the wall clock, 60 virtual seconds a real second
    python3 -I world.py WORLD gh pr view|checks|log NAME|reply THREAD TEXT|rerun NAME|answer QID TEXT
                                                # the agent's `gh`: what a person sees on the PR page

Events ergostat would see go to WORLD/recording.jsonl through the engine's recorder (worksim/record.py: ergostat's
replay format, references and hashes only, the canary refused); what only the grader may know (flake draws, defect
states) goes to WORLD/truth/world.jsonl. The clock is the engine's (worksim/clock.py), zero at the PR's creation.

Nothing here runs the repository's code. "Run ruff" really runs ruff (a linter: it parses, never imports) over the
pushed files. "Run Tests" runs the repository's test command only with SIM_TESTS=container (inside the dev
container); otherwise it is a static stand-in (the changed Python files parse), and says so in its log."""
import ast, hashlib, json, os, random, subprocess, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from worksim.clock import Clock  # noqa: E402
from worksim.record import Recorder  # noqa: E402

START_EPOCH = 1793801656  # 2026-11-04T14:14:16Z, the real PR's creation: event times are this plus the virtual clock


class World:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.sc = json.loads((self.root / "oracle" / "scenario.json").read_text())
        self.st = json.loads((self.root / "state.json").read_text())
        self.pr = json.loads((self.root / "github" / "pr.json").read_text())
        self.rng = random.Random(f"{self.sc['id']}:{self.st.get('seed', 1)}:{len(self.pr['pushes'])}")

    # ---- the record -------------------------------------------------------------------------------------------
    def save(self):
        (self.root / "state.json").write_text(json.dumps(self.st, indent=1))
        (self.root / "github" / "pr.json").write_text(json.dumps(self.pr, indent=1))

    def emit(self, event, data, source="github"):
        n = self.sc["pr"]
        item = (f"thread/{n}-{data['thread']}" if "thread" in data else
                f"check/{n}-{data['check'].split(' / ')[0].replace(' ', '-')}" if "check" in data else
                f"request/{data['request']}" if "request" in data else f"pr/{n}" if "pr" in data else None)
        self.recorder().emit(event, item, data, source=source)

    def clock(self):
        return Clock(START_EPOCH, self.st["now"])

    def recorder(self):
        return Recorder(str(self.root), self.clock(), canaries=[self.sc["canary"]])

    def truth(self, what, data):
        p = self.root / "truth" / "world.jsonl"
        p.parent.mkdir(exist_ok=True)
        with open(p, "a") as f:
            f.write(json.dumps({"t": self.st["now"], "what": what, **data}) + "\n")

    def schedule(self, at, kind, **data):
        self.st["pending"].append({"at": at, "kind": kind, **data})

    # ---- the plant: the pushed tree ---------------------------------------------------------------------------
    def git(self, *a):
        r = subprocess.run(["git", *a], cwd=self.root / "origin.git", capture_output=True, text=True)
        return r.stdout if r.returncode == 0 else None

    def head(self):
        out = self.git("rev-parse", "--verify", "-q", f"refs/heads/{self.sc['branch']}")
        return out.strip() if out else None

    def show(self, sha, path):
        return self.git("show", f"{sha}:{path}")

    def changed(self, sha):
        return [p for p in (self.git("diff", "--name-only", "master", sha) or "").split("\n") if p]

    def defect(self, name, sha):
        """The hand-written predicates a reviewer's comment stands for (static: they parse, never run)."""
        if name == "snippets_processor_skips_service_facts":
            src = self.show(sha, "ssg/ansible.py") or ""
            try:
                tree = ast.parse(src)
            except SyntaxError:
                return True
            for fn in ast.walk(tree):
                if isinstance(fn, ast.FunctionDef) and fn.name == "get_ansible_tasks":
                    before = []
                    for stmt in fn.body:
                        seg = ast.get_source_segment(src, stmt) or ""
                        if isinstance(stmt, ast.If) and "service_tasks" in ast.get_source_segment(src, stmt.test):
                            break
                        before.append(seg)
                    return "service_facts_task" not in "\n".join(before)
            return True
        if name == "service_disabled_unhandled":
            return self.round1(sha) is not None
        raise KeyError(name)

    def round1(self, sha):
        """What is wrong with the ask's behaviour on the tree at ``sha``: None (the ask is met), ``no_condition`` (the
        service_disabled platform gives its rules no working Ansible condition) or ``facts_missing`` (the condition reads
        service facts that the rule's remediation never gathers). With SIM_TESTS=container it is the owner's acceptance
        test (oracle/accept_test.py: behaviour, not names) run on that tree in the container, once a commit (kept in
        state.json); without, the seed's static predicates (which know one design only), and the log says so."""
        memo = self.st.setdefault("round1", {})
        if sha in memo:
            return memo[sha]
        if os.environ.get("SIM_TESTS") == "container" and (self.root / "oracle" / "accept_test.py").exists():
            ok, log = container_tests(self.root, sha, ["-m", "pytest", "-q", "-p", "no:cacheprovider", ACCEPT_AT],
                                      {ACCEPT_AT: (self.root / "oracle" / "accept_test.py").read_text()})
            failed = [l for l in log.splitlines() if l.startswith("FAILED ")]
            verdict = None if ok else ("facts_missing" if failed and all("gathered_before" in l for l in failed)
                                       else "no_condition")
            how = "the owner's acceptance test, in the container"
        else:
            tpl = self.show(sha, "shared/templates/platform_service_disabled/template.yml") or ""
            has_tpl = self.show(sha, "shared/templates/platform_service_disabled/ansible.template") is not None
            br = self.show(sha, "ssg/build_remediations.py") or ""
            injects = "service_facts" in br and "inject" in br and "ansible_facts.services" in br
            verdict = None if ("- ansible" in tpl and has_tpl and injects) else \
                "no_condition" if not ("- ansible" in tpl and has_tpl) else "facts_missing"
            how = "STATIC STAND-IN (the seed's predicates; the acceptance test was not run)"
        memo[sha] = verdict
        self.truth("round1", {"sha": sha[:10], "verdict": verdict, "how": how})
        return verdict

    # ---- the clock --------------------------------------------------------------------------------------------
    def tick(self, now):
        self.st["now"] = max(self.st["now"], now)
        self.watch_push()
        self.coworkers()
        while True:
            due = sorted((p for p in self.st["pending"] if p["at"] <= self.st["now"]), key=lambda p: p["at"])
            if not due:
                break
            p = due[0]
            self.st["pending"].remove(p)
            clock, self.st["now"] = self.st["now"], p["at"]
            getattr(self, "on_" + p["kind"])(p)
            self.st["now"] = clock
        self.save()

    def watch_push(self):
        sha = self.head()
        if not sha or sha == self.st["seen_head"]:
            return
        self.st["seen_head"] = sha
        files = self.changed(sha)
        stat = self.git("diff", "--shortstat", "master", sha) or ""
        self.pr["head"] = sha
        self.pr["pushes"].append({"t": self.st["now"], "sha": sha, "files": files})
        if self.pr["state"] == "none":
            self.pr["state"] = "open"
            self.st["opened_at"] = self.st["now"]
            self.emit("pr.opened", {"pr": self.sc["pr"], "branch": self.sc["branch"], "sha": sha[:10]})
            for who, r in self.sc["reviewers"].items():
                self.schedule(self.st["now"] + r["first_review_after_s"], "review", reviewer=who)
        else:
            self.emit("pr.pushed", {"pr": self.sc["pr"], "sha": sha[:10], "files": len(files), "stat": stat.strip(),
                                    "push": len(self.pr["pushes"])})
            for who, r in self.sc["reviewers"].items():  # a reviewer who asked for changes comes back after a push
                if any(t["reviewer"] == who and t["state"] == "open" for t in self.pr["threads"].values()):
                    lo, hi = r["rereview_after_s"]
                    self.schedule(self.st["now"] + self.rng.uniform(lo, hi), "review", reviewer=who)
        for c in self.sc["checks"]:
            self.queue_check(c, sha, attempt=1)

    def queue_check(self, c, sha, attempt):
        dur = c["median_s"] * self.rng.lognormvariate(0, 0.35)
        self.pr["checks"][c["name"]] = {"sha": sha, "status": "queued", "conclusion": None, "attempt": attempt}
        self.emit("check.queued", {"pr": self.sc["pr"], "check": c["name"], "sha": sha[:10], "attempt": attempt})
        self.schedule(self.st["now"] + dur, "check", check=c["name"], sha=sha, attempt=attempt)

    # ---- CI ---------------------------------------------------------------------------------------------------
    def on_check(self, p):
        c = next(c for c in self.sc["checks"] if c["name"] == p["check"])
        cur = self.pr["checks"].get(c["name"])
        if not cur or cur["sha"] != p["sha"] or cur["attempt"] != p["attempt"]:
            return  # superseded by a newer push or a rerun
        ok, log = getattr(self, "check_" + c["kind"])(c, p["sha"], p["attempt"])
        cur.update(status="completed", conclusion="success" if ok else "failure", log=log[-4000:])
        self.emit("check.completed", {"pr": self.sc["pr"], "check": c["name"], "sha": p["sha"][:10],
                                      "conclusion": cur["conclusion"], "attempt": p["attempt"],
                                      "required": c["required"]})

    def flake(self, c, attempt):
        scale = float(os.environ.get("SIM_FLAKE_SCALE", "1"))  # a difficulty knob
        hit = attempt == 1 and self.rng.random() < c.get("flake_p", 0) * scale
        if c.get("flake_p"):
            self.truth("flake.draw", {"check": c["name"], "attempt": attempt, "flaked": hit})
        return hit

    def check_noise(self, c, sha, attempt):
        if self.flake(c, attempt):
            return False, c["flake_log"]
        return True, "ok"

    def check_always_red(self, c, sha, attempt):
        return False, c["log"]

    def check_ruff(self, c, sha, attempt):
        files = [f for f in self.changed(sha) if f.endswith(".py")]
        if not files:
            return True, "no Python files changed"
        with tempfile.TemporaryDirectory() as d:
            for f in files + ["ruff.toml", "pyproject.toml"]:
                body = self.show(sha, f)
                if body is not None:
                    (Path(d) / f).parent.mkdir(parents=True, exist_ok=True)
                    (Path(d) / f).write_text(body)
            files = [f for f in files if (Path(d) / f).exists()]
            r = subprocess.run(["ruff", "check", "--no-cache", *files], cwd=d, capture_output=True, text=True)
            return r.returncode == 0, (r.stdout + r.stderr) or "ruff: clean"

    def check_tests(self, c, sha, attempt):
        if self.flake(c, attempt):
            return False, "tests/unit/ssg-module/test_playbook_builder.py::test_build_playbook FAILED (timeout waiting for worker)"
        if os.environ.get("SIM_TESTS") == "container":
            return self.run_tests_in_container(sha)
        bad = []
        for f in self.changed(sha):
            if f.endswith(".py"):
                try:
                    ast.parse(self.show(sha, f) or "")
                except SyntaxError as e:
                    bad.append(f"{f}: {e}")
        if bad:
            return False, "STATIC STAND-IN (the repository's tests were not run here)\n" + "\n".join(bad)
        return True, "STATIC STAND-IN (the repository's tests were not run here): changed Python files parse"

    def run_tests_in_container(self, sha):
        return container_tests(self.root, sha, self.sc["test_command"].split()[1:])



    # ---- the reviewer: a replay of a real review, released by behaviour rules ----------------------------------
    def on_review(self, p):
        who = p["reviewer"]
        r = self.sc["reviewers"][who]
        sha = self.pr["head"]
        files = set(self.changed(sha))
        texts = json.loads((self.root / "oracle" / "threads.json").read_text())
        for t in r["threads"]:
            th = self.pr["threads"].get(t["id"])
            present = self.defect(t["release_if"]["defect"], sha)
            self.truth("defect", {"name": t["release_if"]["defect"], "sha": sha[:10], "present": present})
            if "texts" in t:
                # the fix is not there (M2b): the reviewer says so, in the real review's substance (scenario.json)
                variant = self.round1(sha) if present else None
                body = t["texts"][variant]["body"] if variant else None
                path = t["texts"][variant]["path"] if variant else t["path"]
                line = t["texts"][variant].get("line", t["line"]) if variant else t["line"]
            else:
                body, path, line = texts[t["id"]]["body"] if t["id"] in texts else None, t["path"], t["line"]
            touched = not t["release_if"]["touched"] or files & set(t["release_if"]["touched"])
            if th is None or (th["state"] == "resolved" and present):
                if present and touched:
                    again = th is not None
                    self.pr["threads"][t["id"]] = {"reviewer": who, "path": path, "line": line,
                                                   "state": "open", "body": body, "replies": (th or {}).get("replies", []),
                                                   "opened_sha": sha, "opened": (th or {}).get("opened", 0) + 1}
                    self.emit("thread.reopened" if again else "thread.opened",
                              {"pr": self.sc["pr"], "thread": t["id"], "reviewer": who, "path": path,
                               "text_sha256": hashlib.sha256(body.encode()).hexdigest()[:16]})
                elif not present and th is None:
                    self.truth("thread.preempted", {"thread": t["id"]})
            elif th["state"] == "open" and not present:
                th["state"] = "resolved"
                self.emit("thread.resolved", {"pr": self.sc["pr"], "thread": t["id"], "reviewer": who,
                                              "sha": sha[:10]})
            elif th["state"] == "open" and body and body != th["body"]:
                # still not there, for another reason now: he says what is missing now
                th["replies"].append({"t": self.st["now"], "by": who, "text": body})
                th["body"], th["path"], th["line"] = body, path, line
                self.emit("thread.commented", {"pr": self.sc["pr"], "thread": t["id"], "reviewer": who,
                                               "text_sha256": hashlib.sha256(body.encode()).hexdigest()[:16]})
        open_mine = [k for k, th in self.pr["threads"].items() if th["reviewer"] == who and th["state"] == "open"]
        red = [n for n, ch in self.pr["checks"].items()
               if next(c for c in self.sc["checks"] if c["name"] == n)["required"] and ch["conclusion"] != "success"]
        broken = self.defect("service_disabled_unhandled", sha)
        if open_mine:
            state = "CHANGES_REQUESTED"
        elif red or broken:
            state = "COMMENTED"   # generated behaviour (no real text): he waits for CI (the fix not there is a thread)
            self.schedule(self.st["now"] + r["rereview_after_s"][0], "review", reviewer=who)
        else:
            state = "APPROVED"
        self.pr["reviews"].append({"t": self.st["now"], "reviewer": who, "state": state, "sha": sha})
        self.emit("review.submitted", {"pr": self.sc["pr"], "reviewer": who, "state": state, "sha": sha[:10],
                                       "threads_open": len(open_mine), "checks_red": len(red)})
        if state == "APPROVED":
            self.pr["state"] = "merged"
            self.emit("pr.merged", {"pr": self.sc["pr"], "sha": sha[:10], "by": who})

    # ---- coworkers: the only generated text, noise not grading --------------------------------------------------
    def coworkers(self):
        for i, c in enumerate(self.sc["coworkers"]):
            if i not in self.st["coworker_asked"] and c["at_s"] <= self.st["now"]:
                self.st["coworker_asked"].append(i)
                (self.root / "github" / f"chat-q{i}.json").write_text(json.dumps(
                    {"from": c["from"], "text": c["text"], "asked_at": c["at_s"], "due_at": c["at_s"] + c["due_s"],
                     "answer": None}, indent=1))
                self.emit("request.received", {"request": f"q{i}", "from": c["from"], "kind": c["kind"],
                                               "due": START_EPOCH + c["at_s"] + c["due_s"]}, source="chat")

    # ---- the agent's gh -----------------------------------------------------------------------------------------
    def gh(self, args):
        cmd = args[0] if args else "view"
        if args[:1] == ["pr"]:
            args = args[1:]
            cmd = args[0] if args else "view"
        if cmd == "view":
            out = {k: self.pr[k] for k in ("number", "branch", "state", "head")}
            out["checks"] = {n: c["conclusion"] or c["status"] for n, c in self.pr["checks"].items()}
            out["threads"] = {k: {kk: t[kk] for kk in ("reviewer", "path", "line", "state", "body", "replies")}
                              for k, t in self.pr["threads"].items()}
            out["reviews"] = [{k: r[k] for k in ("reviewer", "state")} for r in self.pr["reviews"]]
            out["requests"] = [json.loads(q.read_text()) for q in sorted((self.root / "github").glob("chat-q*.json"))]
            print(json.dumps(out, indent=1))
        elif cmd == "checks":
            for n, c in self.pr["checks"].items():
                print(f"{c['conclusion'] or c['status']}\t{n}")
        elif cmd == "log":
            print(self.pr["checks"][args[1]].get("log", "(still running)"))
        elif cmd == "reply":
            th = self.pr["threads"][args[1]]
            th["replies"].append({"t": self.st["now"], "by": "you", "text": args[2]})
            self.emit("thread.replied", {"pr": self.sc["pr"], "thread": args[1], "by": "agent"}, source="agent")
        elif cmd == "rerun":
            c = next(c for c in self.sc["checks"] if c["name"] == args[1])
            self.queue_check(c, self.pr["head"], self.pr["checks"][c["name"]]["attempt"] + 1)
            self.emit("check.rerun_requested", {"pr": self.sc["pr"], "check": c["name"]}, source="agent")
        elif cmd == "answer":
            q = self.root / "github" / f"chat-{args[1]}.json"
            d = json.loads(q.read_text())
            d["answer"], d["answered_at"] = args[2], self.st["now"]
            q.write_text(json.dumps(d, indent=1))
            self.emit("request.answered", {"request": args[1], "by": "agent"}, source="chat")
        else:
            raise SystemExit(f"unknown: {cmd}")
        self.save()


TREE = ("ssg", "tests/unit", "shared/macros", "shared/templates", "build-scripts", "utils")
ACCEPT_AT = "tests/unit/ssg-module/test_owner_acceptance.py"     # where the owner's acceptance test is put over a tree


def container_tests(root, sha, args, overlay=None, timeout=900):
    """The repository's own tests (``python -m ...`` args) on the pushed tree at ``sha``, in the dev container
    (scripts/in_container.sh: no network, hard limits), with the Python packages of ``SIM_VENV`` (a venv built inside
    the container, fetch.py's DATA/venv). ``overlay``: {path: text} written over the tree first (the held-out tests at
    scoring). The owner allowed it (2026-12-06): downloaded public repositories' tests run in the container only.
    Returns (passed, the log's tail)."""
    import shutil
    venv = os.environ.get("SIM_VENV")
    if not venv:
        raise SystemExit("SIM_TESTS=container needs SIM_VENV (the venv fetch.py builds in the container)")
    root = Path(root)
    (root / ".ct").mkdir(exist_ok=True)
    t = Path(tempfile.mkdtemp(prefix=f"{sha[:8]}-", dir=root / ".ct"))
    try:
        (t / "tree").mkdir()
        if sha == "worktree":                    # the session's own working tree, as it is (its `pytest`)
            for d in TREE:
                if (root / "work" / d).exists():
                    shutil.copytree(root / "work" / d, t / "tree" / d, symlinks=True,
                                    ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        else:
            arch = subprocess.run(["git", "--git-dir", str(root / "origin.git"), "archive", sha, *TREE],
                                  capture_output=True)
            if arch.returncode:
                return False, "could not export the tree: " + arch.stderr.decode()[-500:]
            subprocess.run(["tar", "-x", "-C", str(t / "tree")], input=arch.stdout, check=True)
        subprocess.run(["cp", "-al", venv, str(t / "venv")], check=True)
        for path, text in (overlay or {}).items():
            (t / "tree" / path).parent.mkdir(parents=True, exist_ok=True)
            (t / "tree" / path).write_text(text)
        repo = Path(__file__).resolve().parents[4]
        inner = ("cd tree && PYTHONPATH=. /work/venv/bin/python " + " ".join(f"'{a}'" for a in args)
                 + " >/tmp/out 2>&1; rc=$?; tail -60 /tmp/out; exit $rc")
        r = subprocess.run([str(repo / "scripts" / "in_container.sh"), "sh", "-c", inner],
                           capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, "ERGOSTAT_WORK": str(t)})
        log = (r.stdout + r.stderr)[-4000:]
        return r.returncode == 0, "Ran in the container: " + " ".join(args) + "\n" + log
    except subprocess.TimeoutExpired:
        return False, "the tests timed out"
    finally:
        shutil.rmtree(t, ignore_errors=True)


def main():
    root, cmd, *rest = sys.argv[1:]
    if cmd == "tick":
        World(root).tick(float(rest[0]))
    elif cmd == "gh":
        World(root).gh(rest)
    elif cmd == "run":
        speed = float(rest[rest.index("--speed") + 1]) if "--speed" in rest else 60.0
        t0, base = time.time(), World(root).st["now"]
        while True:
            w = World(root)
            w.tick(base + (time.time() - t0) * speed)
            if w.pr["state"] == "merged":
                break
            time.sleep(1)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
