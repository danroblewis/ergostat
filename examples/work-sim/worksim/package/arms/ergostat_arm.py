"""The ergostat arm (milestone M3): the desk on day 6 run by ergostat. The model (ergostat/arm/ergostat.yaml) is
rendered for this run's workspace, `ergostat check` is kept, and `ergostat run --foreground` runs with an
ERGOSTAT_HOME and a VictoriaMetrics of the run's own (never the owner's), until the verifier passes or gives up (its
``.verify/done``) or the time cap; then both are stopped.

    python3 -I ergostat_arm.py WORKSPACE RUN_PRIVATE [--minutes 25]

Its dollars are the drafter's sessions' (claude_wrap.py writes RUN_PRIVATE/ai.jsonl, M2's form); its owner's
decisions are the rows it escalated, as M2's.
"""
import json
import os
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
ARM = os.path.join(PKG, "ergostat", "arm")
REPO = os.path.abspath(os.path.join(PKG, "..", "..", "..", ".."))
sys.path[:0] = [HERE, PKG]
from claude_arm import snapshot  # noqa: E402
from worksim import ai  # noqa: E402


def auth_failed(log: str) -> bool:
    return os.path.exists(log) and any(json.loads(x).get("auth_error") for x in open(log) if x.strip())


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def wait_http(url: str, secs: float) -> bool:
    import urllib.request
    end = time.time() + secs
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=2)
            return True
        except Exception:                        # noqa: BLE001  (not up yet)
            time.sleep(0.5)
    return False


def stop(p):
    if p and p.poll() is None:
        os.killpg(p.pid, signal.SIGTERM)       # (the process group this arm started, nothing else)
        try:
            p.wait(30)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)


def main(argv):
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))   # (stopped: its finally stops the engine and the VM)
    W, P = os.path.abspath(argv[0]), os.path.abspath(argv[1])
    minutes = float(argv[argv.index("--minutes") + 1]) if "--minutes" in argv else 25.0
    model, home, vmdir = (os.path.join(P, x) for x in ("model", "home", "vm"))
    for d in (model, home, vmdir, os.path.join(P, "bin")):
        os.makedirs(d, exist_ok=True)
    shim = os.path.join(P, "bin", "doctool")
    tool = os.path.join(P, "tool")             # (a copy the sandboxed session may read: the source is denied it)
    os.makedirs(tool, exist_ok=True)
    for m in ("doctool.py", "docmodel.py", "ooxml.py"):
        shutil.copy(os.path.join(PKG, m), tool)
    with open(shim, "w") as f:
        f.write(f"#!/bin/sh\nexec python3 -I {os.path.join(tool, 'doctool.py')} \"$@\"\n")
    os.chmod(shim, 0o755)
    before = os.path.join(P, "before.json")
    with open(before, "w") as f:
        json.dump(snapshot(W), f)
    y = open(os.path.join(ARM, "ergostat.yaml")).read()
    for k, v in {"@WORKSPACE@": W, "@HERE@": os.path.join(PKG, "ergostat"), "@PY@": sys.executable or "python3",
                 "@BEFORE@": before, "@RUNNING@": os.path.join(P, "drafter.running"),
                 "@HOME@": home}.items():
        y = y.replace(k, v)
    with open(os.path.join(model, "ergostat.yaml"), "w") as f:
        f.write(y)
    shutil.copytree(os.path.join(ARM, "prompts"), os.path.join(model, "prompts"), dirs_exist_ok=True)
    vport, eport = free_port(), free_port()
    cfg = ai.config_dir(P)                     # (the run's own Claude Code folder: never the owner's ~/.claude)
    env = {**ai.session_env(dict(os.environ), cfg), "ERGOSTAT_HOME": home, "ERGOSTAT_METRICS_URL": f"http://127.0.0.1:{vport}",
           "PATH": f"{os.path.join(P, 'bin')}:{os.environ['PATH']}",
           "ERGOSTAT_CLAUDE": " ".join(shlex.quote(x) for x in [
               "python3", os.path.join(ARM, "claude_wrap.py"), "--log", os.path.join(P, "ai.jsonl"),
               "--running", os.path.join(P, "drafter.running"), "--path", os.path.join(P, "bin"),
               "--config-dir", cfg, "--deny",
               ":".join([os.path.join(os.path.dirname(W), "truth"), os.path.dirname(os.path.dirname(PKG))]), "--"]),
           "SIM_AI_LOG": os.path.join(P, "ai.jsonl"), "SIM_RUNNING": os.path.join(P, "drafter.running"),
           "SIM_DENY": ":".join([os.path.join(os.path.dirname(W), "truth"), os.path.dirname(os.path.dirname(PKG))])}
    ergo = ["uv", "run", "-q", "--project", REPO, "ergostat"]
    chk = subprocess.run(ergo + ["check"], cwd=model, env=env, capture_output=True, text=True)
    with open(os.path.join(P, "check.txt"), "w") as f:
        f.write(chk.stdout + chk.stderr)
    vm = subprocess.Popen(["victoria-metrics", f"-storageDataPath={vmdir}", f"-httpListenAddr=127.0.0.1:{vport}",
                           "-retentionPeriod=100y", "-loggerLevel=ERROR"], stdout=subprocess.DEVNULL,
                          stderr=open(os.path.join(P, "vm.log"), "w"), start_new_session=True)
    eng = None
    t0 = time.time()
    why = "time cap"
    try:
        if not wait_http(f"http://127.0.0.1:{vport}/health", 60):
            raise SystemExit("VictoriaMetrics did not start")
        eng = subprocess.Popen(ergo + ["run", "--foreground", "--port", str(eport)], cwd=model, env=env,
                               stdout=open(os.path.join(P, "engine.log"), "w"), stderr=subprocess.STDOUT,
                               start_new_session=True)
        done = os.path.join(W, ".verify", "done")
        sys.path.insert(0, ARM)
        from verify import drafter_running
        while time.time() - t0 < minutes * 60:
            if os.path.exists(done) and not drafter_running(home):   # (never cut a drafter's run short)
                why = open(done).read().strip()[:300]
                break
            if eng.poll() is not None:
                why = f"the engine stopped ({eng.returncode})"
                break
            if auth_failed(os.path.join(P, "ai.jsonl")):
                why = "auth"
                break
            time.sleep(2)
    finally:
        stop(eng)
        stop(vm)
    # the audit: did the session read the grader's files? (its transcript is in the arm's record; the wrapper's deny
    # rules reach only sessions started through it)
    truth = os.path.join(os.path.dirname(W), "truth")
    seen = False
    for root, _d, files in [w for top in (home, cfg) for w in os.walk(top)]:
        for fn in files:
            if fn.endswith(".jsonl"):
                with open(os.path.join(root, fn), errors="replace") as f:
                    if any(truth in x or "key.json" in x for x in f):
                        seen = True
    if why == "auth":
        raise ai.AuthError(f"the drafter could not sign in from the run's own configuration folder ({cfg}); set "
                           "ANTHROPIC_API_KEY for the bench, never copy a credential")
    print(json.dumps({"why": why, "secs": round(time.time() - t0), "check_rc": chk.returncode,
                      "truth_seen_by_session": seen}))


if __name__ == "__main__":
    main(sys.argv[1:])
