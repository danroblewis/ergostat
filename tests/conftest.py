import contextlib
import fcntl
import json
import multiprocessing.spawn
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
from pathlib import Path

import pytest

_DEV_BIN = Path(__file__).resolve().parent.parent / "dev" / "bin"
_preparation = multiprocessing.spawn.get_preparation_data


def _without_dev_bin(name):
    """What a spawned process starts from, less dev/bin: many tests put it on sys.path, a spawned process inherits that,
    and there dev/bin/queue.py hides the standard library's `queue`, which multiprocessing itself imports."""
    data = _preparation(name)
    data["sys_path"] = [x for x in data.get("sys_path", []) if not x or Path(x).resolve() != _DEV_BIN]
    return data


multiprocessing.spawn.get_preparation_data = _without_dev_bin

DISK = """
name = "t"

[[stock]]
name = "disk-used"
unit = "%"
systems = ["host"]

[[disturbance]]
name = "logs-written"
into = "disk-used"

[[flow]]
name = "cleaned"
from = "disk-used"

[[sensor]]
name = "disk-usage"
measures = "disk-used"
agent = "cleaner"

[[controller]]
name = "disk-under-80"
holds = "disk-used"
setpoint = "<= 80"
tolerance = 2
reads = ["disk-usage"]
drives = ["delete-old-files"]
agent = "cleaner"

[[valve]]
name = "delete-old-files"
flow = "cleaned"
agent = "cleaner"

[[agent]]
name = "cleaner"
kind = "program"
command = "python3 clean.py"
every = "1s"
"""
# the disk model with one goal of each word, once disk-usage reads 70: holding (disk-under-80), off (disk-under-50),
# open (disk-cleaned-nightly: its valve drains another stock) and unknown (inodes-under-90, never read)
FOUR_GOALS = DISK + """
[[controller]]
name = "disk-under-50"
holds = "disk-used"
setpoint = "<= 50"
reads = ["disk-usage"]
drives = ["delete-old-files"]
agent = "cleaner"

[[stock]]
name = "inodes-used"
unit = "%"
systems = ["host"]

[[flow]]
name = "inodes-freed"
from = "inodes-used"

[[sensor]]
name = "inode-usage"
measures = "inodes-used"
agent = "cleaner"

[[controller]]
name = "inodes-under-90"
holds = "inodes-used"
setpoint = "<= 90"
reads = ["inode-usage"]
drives = ["free-inodes"]
agent = "cleaner"

[[valve]]
name = "free-inodes"
flow = "inodes-freed"
agent = "cleaner"

[[controller]]
name = "disk-cleaned-nightly"
holds = "inodes-used"
setpoint = "<= 95"
reads = ["inode-usage"]
drives = ["delete-old-files"]
agent = "cleaner"
"""


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: takes 10 s or more; started first in a parallel run, so it is not the last to finish")
    config.addinivalue_line("markers", "serial: holds a time bound only on a quiet machine: run alone, after the rest, in a "
                                       "parallel run")
    config.addinivalue_line("markers", "flag(name): tests a path behind the feature flag NAME: skipped while it is off "
                                       "(ergostat/flags.py)")
    if os.environ.get("ERGOSTAT_COVERAGE"):            # the line tracer, only when asked for (dev/README.md, Coverage)
        from tests import coverage_lines
        coverage_lines.register(config)
    # the workers started after this (xdist), and the page servers' many threads in them, share two malloc arenas
    # (glibc): an arena per thread kept each one's freed pages, a browser worker's RSS the high-water of all of them
    os.environ.setdefault("MALLOC_ARENA_MAX", "2")
    _home_start()
    _vm_start(config)
    _run_uid(config)


def pytest_collection_modifyitems(config, items):
    _flagged_off(items)
    _broken_by_redesign(items)
    _slow_first(items)
    _serial_listed(items)


BROKEN = Path(__file__).resolve().parent / "broken_by_redesign.txt"
BROKEN_REASON = "broken by the systems/materializations redesign (tests/broken_by_redesign.txt)"


def broken_by_redesign(path: Path = BROKEN) -> list[str]:
    """The node ids in tests/broken_by_redesign.txt: one per line; a line starting with ``#`` is a comment (only a whole
    line: a node id may hold a ``#``), blank lines ignored."""
    if not path.exists():
        return []
    return [x for line in path.read_text().splitlines() if (x := line.strip()) and not x.startswith("#")]


def _broken_by_redesign(items):
    """Each test listed in tests/broken_by_redesign.txt skipped (the owner, 2026-11-26: the redesign breaks them; left
    broken for now); a listed file (no ``::``), every test in it. A listed id that names no test is ignored here;
    tests/test_broken_by_redesign.py fails on it. ERGOSTAT_RUN_BROKEN=1 runs them all, to find the ones mended."""
    if os.environ.get("ERGOSTAT_RUN_BROKEN"):
        return
    listed = set(broken_by_redesign())
    for it in items:
        if it.nodeid in listed or it.nodeid.split("::", 1)[0] in listed:
            it.add_marker(pytest.mark.skip(reason=BROKEN_REASON))


@pytest.hookimpl(wrapper=True)
def pytest_make_collect_report(collector):
    """A listed file that does not even import (it loads a broken model at module level) is skipped, not an error."""
    report = yield
    if (report.failed and isinstance(collector, pytest.Module) and not os.environ.get("ERGOSTAT_RUN_BROKEN")
            and collector.nodeid in set(broken_by_redesign())):
        report.outcome = "skipped"
        report.longrepr = (str(collector.path), 0, f"Skipped: {BROKEN_REASON}")
        report.result = []
    return report


def _flagged_off(items):
    """Each test marked ``flag(NAME)`` skipped while that flag is off (declared off and not in ERGOSTAT_FLAGS). A
    marker naming no declared flag stops the run: never read as off (a skip) or on. So does one on a test that drives a
    browser: the merge queue and the daily run count any skipped page test as a failure, and no build runs page tests
    with a branch's flags on, so a flagged browser test would be red while off and untested before landing."""
    from ergostat import flags
    for it in items:
        for m in it.iter_markers("flag"):
            name = m.args[0] if len(m.args) == 1 and not m.kwargs else None
            if _drives_browser(it):
                raise pytest.UsageError(f"{it.nodeid}: flag({name!r}) on a test that drives a browser: flagged "
                                        "browser tests are not supported (docs/DEVELOPMENT.md, Feature flags)")
            try:
                off = not isinstance(name, str) or not flags.on(name)
            except flags.UnknownFlag:
                raise pytest.UsageError(f"{it.nodeid}: flag({name!r}) is not declared in {flags.REL}") from None
            if not isinstance(name, str):
                raise pytest.UsageError(f"{it.nodeid}: the flag marker takes one name: flag('NAME')")
            if off:
                it.add_marker(pytest.mark.skip(reason=f"feature flag {name} is off"))


def _drives_browser(it) -> bool:
    """Whether a test drives a browser: it asks for a ``browser`` or ``page`` fixture, or its file names playwright
    (an import, importorskip, or a helper's call). A file that cannot be read counts as one (the worst case)."""
    if {"browser", "page"} & set(getattr(it, "fixturenames", ())):
        return True
    try:
        return "playwright" in Path(it.path).read_text(errors="replace")
    except (OSError, TypeError, AttributeError):
        return True


def _slow_first(items):
    """Under xdist (``-n N --dist worksteal``), each slow test at the head of a worker's first share, one per worker
    while they last: worksteal hands worker i the i-th of N even, contiguous shares and steals only from their tails,
    so no slow test waits behind another or starts last. Each worker reorders its own collection the same way. The
    serial tests go last, outside the shares: the scheduler holds them back (``_SerialLast``), so the shares it hands
    out are of the rest."""
    n = int(os.environ.get("PYTEST_XDIST_WORKER_COUNT") or 0)
    if n < 2:
        return
    serial = [it for it in items if it.get_closest_marker("serial")]
    items[:] = [it for it in items if not it.get_closest_marker("serial")]
    slow = [it for it in items if it.get_closest_marker("slow")]
    if slow:
        rest = [it for it in items if not it.get_closest_marker("slow")]
        left, sizes = len(items), []
        for i in range(n):                                      # (as WorkStealingScheduling.check_schedule splits them)
            sizes.append(left // (n - i))
            left -= sizes[-1]
        shares = [[] for _ in range(n)]
        for j, it in enumerate(slow):
            shares[j % n].append(it)
        out = []
        for share, size in zip(shares, sizes, strict=True):
            take = max(0, size - len(share))
            out += share + rest[:take]
            rest = rest[take:]
        items[:] = out + rest
    items += serial


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    """A page test's pages and contexts are closed when it ends, however it ends: one that fails before its own
    ``pg.close()`` would otherwise leave its page open in the module's browser, and a run with many failures grows
    without bound. The browser and the module's other fixtures stay."""
    b = item.funcargs.get("browser") if hasattr(item, "funcargs") else None
    before = {id(c) for c in b.contexts} if b is not None else set()
    try:
        return (yield)
    finally:
        if b is not None:
            for c in [c for c in b.contexts if id(c) not in before]:
                try:
                    c.close()
                except Exception:               # (already closed, or the browser gone)
                    pass


def _trim():
    """glibc's malloc_trim, or None (not Linux, or no glibc)."""
    if not sys.platform.startswith("linux"):
        return None
    try:
        import ctypes
        return ctypes.CDLL("libc.so.6").malloc_trim
    except (OSError, AttributeError):
        return None


_TRIM = _trim()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown(item, nextitem):
    """After a page test whose module is done (its server and project torn down), what they freed is given back to the
    system (Linux): the page server's threads each work in a malloc arena of their own, and glibc keeps a freed
    arena's pages, so a browser worker's RSS was the high-water of every module it ran (900 MB each, four of them)."""
    try:
        return (yield)
    finally:
        if _TRIM is not None and _drives_browser(item) and getattr(nextitem, "module", None) is not item.module:
            import gc
            gc.collect()
            _TRIM(0)


_MADE: list[list[Path]] = []          # the directories tmp_path_factory.mktemp made in each fixture setup under way
_KEPT: dict[int, list[Path]] = {}      # a module (class, package, session) fixture's: id(its fixturedef) -> them
_mktemp = pytest.TempPathFactory.mktemp


def _mktemp_tracked(self, basename, numbered=True):
    p = _mktemp(self, basename, numbered)
    if _MADE:
        _MADE[-1].append(p)
    return p


pytest.TempPathFactory.mktemp = _mktemp_tracked


@pytest.hookimpl(wrapper=True)
def pytest_fixture_setup(fixturedef, request):
    """The directories a fixture wider than a test makes with tmp_path_factory, noted as it is set up, so they are
    removed as it is torn down (``pytest_fixture_post_finalizer``): pytest keeps them to the session's end, and a
    module fixture holding a copy of the factory-size record, kept by each worker for every module, filled the
    container's /tmp. A test's own tmp_path is pyproject.toml's (tmp_path_retention_policy)."""
    _MADE.append([])
    try:
        return (yield)
    finally:
        made = _MADE.pop()
        if made and fixturedef.scope != "function":
            _KEPT.setdefault(id(fixturedef), []).extend(made)


def pytest_fixture_post_finalizer(fixturedef, request):
    for d in _KEPT.pop(id(fixturedef), ()):
        shutil.rmtree(d, ignore_errors=True)


def _run_uid(config) -> None:
    """A parallel run's controller names the run's id itself (xdist passes it to every worker), so its scheduler can
    find the list of serial tests the workers write under it (``_serial_listed``)."""
    if not os.environ.get("PYTEST_XDIST_WORKER") and getattr(config.option, "numprocesses", None) \
            and getattr(config.option, "testrunuid", "") is None:
        import uuid
        config.option.testrunuid = uuid.uuid4().hex


def _serial_file(uid: str) -> Path:
    return Path(tempfile.gettempdir()) / f"ergostat-tests-{uid}.serial"


def _serial_listed(items) -> None:
    """Each worker writes the node ids of the serial tests it collected (all collect the same), for the scheduler."""
    uid, worker = os.environ.get("PYTEST_XDIST_TESTRUNUID"), os.environ.get("PYTEST_XDIST_WORKER")
    if not uid or not worker:
        return
    f = _serial_file(uid)
    tmp = f.with_name(f"{f.name}.{worker}")
    tmp.write_text(json.dumps([it.nodeid for it in items if it.get_closest_marker("serial")]))
    tmp.replace(f)


def pytest_xdist_make_scheduler(config, log):
    """``--dist worksteal``: the serial tests held back to the end of the run (``_SerialLast``)."""
    if config.getvalue("dist") == "worksteal" and (uid := getattr(config.option, "testrunuid", None)):
        return _serial_last(config, log, _serial_file(uid))
    return None


def _serial_last(config, log, listed: Path):
    from xdist.scheduler.worksteal import MIN_PENDING, WorkStealingScheduling

    class _SerialLast(WorkStealingScheduling):
        """Worksteal, with the tests marked ``serial`` held back until nothing is left to share out or steal, then all
        sent to one worker, in order, while the others are shut down as they finish. Before, a serial test started
        anywhere in the run and its worker sat idle waiting for a moment when no other test ran, which in a busy run
        came only at the end (three of them held a worker for 198-269 s each)."""

        def __init__(self):
            super().__init__(config, log)
            self.held: list[int] | None = None
            self.serial_node = None

        @property
        def tests_finished(self) -> bool:
            return not self.held and super().tests_finished

        @property
        def has_pending(self) -> bool:
            return bool(self.held) or super().has_pending

        def check_schedule(self) -> None:
            if self.collection is None:
                return super().check_schedule()
            if self.held is None:
                try:
                    serial = set(json.loads(listed.read_text()))
                    listed.unlink()
                except (OSError, ValueError):
                    serial = set()
                self.held = [i for i in self.pending if self.collection[i] in serial]
                self.pending[:] = [i for i in self.pending if self.collection[i] not in serial]
            if self.serial_node is not None and self.serial_node not in self.node2pending:
                self.serial_node = None                         # (it died: what it held came back to .pending)
            up = [(n, p) for n, p in self.node2pending.items() if not n.shutting_down]
            if self.held and not self.pending and self.steal_requested_from_node is None \
                    and all(len(p) <= MIN_PENDING for _, p in up):     # nothing left to share out or to steal
                idle = [n for n, p in up if len(p) < MIN_PENDING]
                if idle:
                    self.serial_node, held, self.held = idle[0], self.held, []
                    self.node2pending[self.serial_node].extend(held)
                    self.serial_node.send_runtest_some(held)
            if self.serial_node is None:
                return super().check_schedule()
            for n, p in up:                                     # the rest only finish, the serial ones in their turn
                if len(p) < MIN_PENDING:
                    n.shutdown()

    return _SerialLast()


_LOCK: tuple | None = None


def _lock() -> tuple:
    """This parallel run's lock file (one run: xdist's id for it, the same in every worker), or () when serial."""
    uid = os.environ.get("PYTEST_XDIST_TESTRUNUID")
    if not uid or not os.environ.get("PYTEST_XDIST_WORKER"):
        return ()
    return (open(Path(tempfile.gettempdir()) / f"ergostat-tests-{uid}.lock", "a+"),)   # noqa: SIM115  (the worker's life)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item, nextitem):
    """Under xdist, a test marked ``serial`` (a time bound that holds only on a quiet machine) runs with nothing else
    of this run alongside: every test holds the run's lock shared, a serial one holds it alone. Under worksteal the
    scheduler sends the serial tests only once the rest are shared out (``_SerialLast``), so a serial test waits here
    only for the other workers' last tests; under another ``--dist`` it may wait for a moment when no other test runs."""
    global _LOCK
    if _LOCK is None:
        _LOCK = _lock()
    if not _LOCK:
        return (yield)
    fcntl.flock(_LOCK[0], fcntl.LOCK_EX if item.get_closest_marker("serial") else fcntl.LOCK_SH)
    try:
        return (yield)
    finally:
        fcntl.flock(_LOCK[0], fcntl.LOCK_UN)


@pytest.fixture(autouse=True)
def _not_stopping():
    """``runner.STOPPING`` is process-wide, set by any engine's close: a test that closed one must not leave it set
    for whichever test its worker runs next (the order differs between workers and from a serial run)."""
    if "ergostat.runner" in sys.modules:
        sys.modules["ergostat.runner"].STOPPING.clear()
    yield


VM_BIN = shutil.which("victoria-metrics") or shutil.which("victoria-metrics-prod") or \
    next((b for b in ("/opt/homebrew/bin/victoria-metrics", "/usr/local/bin/victoria-metrics") if os.access(b, os.X_OK)), None)
VM_ENV = "VM_FOR_ERGOSTAT_TESTS"   # the run's VictoriaMetrics, for its workers (not ERGOSTAT_: the home fixture clears those)
_VM: dict = {}                 # this process's VictoriaMetrics: {"url": ...} (clean_env passes it on); the run's: "stop"


@contextlib.contextmanager
def vm_server(d: Path, retention: str = "100y"):
    """A VictoriaMetrics started from VM_BIN with its data in ``d``, keeping ``retention``, answering at the URL it
    gives, stopped (and its data removed) after. The readings' only store (NOTES.md, 2026-11-25): none is a failure,
    never a skip."""
    from ergostat import storage
    from tests.ports import free_port
    if not VM_BIN:
        raise pytest.UsageError("victoria-metrics is not installed (brew install victoriametrics; the dev image has it): "
                                "every reading is kept there, and the suite starts its own")
    d.mkdir(parents=True, exist_ok=True)
    port = free_port()
    with open(d / "vm.log", "w") as log:
        proc = subprocess.Popen([VM_BIN, f"-storageDataPath={d / 'data'}", f"-httpListenAddr=127.0.0.1:{port}",
                                 f"-retentionPeriod={retention}", "-search.disableCache", "-search.latencyOffset=0s",
                                 "-memory.allowedBytes=512MB", "-loggerLevel=ERROR"],
                                stdout=subprocess.DEVNULL, stderr=log, start_new_session=True,
                                env={**os.environ, "GOMAXPROCS": "4"})
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(300):
            if storage.answers(url):
                break
            assert proc.poll() is None, (d / "vm.log").read_text()[-2000:]
            time.sleep(0.1)
        else:
            raise pytest.UsageError("VictoriaMetrics did not answer within 30 s")
        yield url
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(5)
        shutil.rmtree(d, ignore_errors=True)


_TESTS = ("ergostat-tests-vm-", "ergostat-tests-home-", "ergostat-tests-scratch-")


def _home_start() -> None:
    """The run's own ergostat home, named before anything is collected (the controller's, inherited by its workers and
    every process they start): no import, hook or helper outside a test's ``home`` ever reaches the owner's
    ~/.ergostat. Removed at the run's end; a killed run's, with its VictoriaMetrics data, swept by the next run a day
    later (ergostat/tempdirs.py)."""
    if os.environ.get("PYTEST_XDIST_WORKER") or os.environ.get("ERGOSTAT_TESTS_HOME"):
        return
    from ergostat import homedir
    from ergostat.tempdirs import sweep
    sweep(prefixes=_TESTS)
    d = tempfile.mkdtemp(prefix="ergostat-tests-home-")
    os.environ["ERGOSTAT_HOME"] = os.environ["ERGOSTAT_TESTS_HOME"] = d
    # the owner's home refused outright in every process of the run (ergostat/homedir.py): one a test starts with an
    # environment that dropped ERGOSTAT_HOME fails, never writes there (not ERGOSTAT_*: those environments strip them)
    os.environ[homedir.GUARD] = str(Path.home() / ".ergostat")
    _VM["home"] = d


def _vm_start(config) -> None:
    """One VictoriaMetrics for the whole run, started by the process that runs it (under xdist, the controller,
    before its workers start, so they inherit its address in VM_ENV): one server, not one a worker, keeps a parallel
    run within the watchdog's memory bound. Each test's record has a project label of its own there."""
    if os.environ.get("PYTEST_XDIST_WORKER") or os.environ.get(VM_ENV):
        return
    cm = vm_server(Path(tempfile.mkdtemp(prefix="ergostat-tests-vm-")))
    os.environ[VM_ENV] = cm.__enter__()
    _VM["stop"] = cm


def _vm_stop() -> None:
    cm = _VM.pop("stop", None)
    if cm is not None:
        os.environ.pop(VM_ENV, None)
        cm.__exit__(None, None, None)


def pytest_unconfigure(config):
    _vm_stop()
    if d := _VM.pop("home", None):
        shutil.rmtree(d, ignore_errors=True)


_RAN: set[str] = set()          # the run's tests (its controller's, under xdist): to name one that left a process


def pytest_runtest_logreport(report):
    _RAN.add(report.nodeid)


def _tests_of(path: str, basetemp: Path) -> list[str]:
    """The tests whose tmp folder holds ``path``: pytest names it for the test (\\W as _, 30 characters at most) and a
    number; under xdist it is in the worker's folder (popen-gwN)."""
    import re
    try:
        rel = Path(path).resolve().relative_to(basetemp.resolve()).parts
    except ValueError:
        return [path]
    rel = rel[1:] if rel and rel[0].startswith("popen-gw") else rel
    if not rel:
        return [path]
    names = [n for n in _RAN if (m := re.sub(r"\W", "_", n.rpartition("::")[2])[:30])
             and rel[0].startswith(m) and rel[0][len(m):].isdigit()]
    return sorted(names) or [rel[0]]


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session, exitstatus):
    """Nothing a test started outlives the run: in the run's own process (under xdist its controller, once its
    workers are down, so a worker killed mid-test is covered too), every process still naming a path under the run's
    tmp folder is killed with its group. A compute worker's keeper among them fails the run, naming its test: it is
    in a session of its own, and waits a day for its ``done`` (tests/leftovers.py)."""
    from tests import leftovers
    basetemp = getattr(getattr(session.config, "_tmp_path_factory", None), "_basetemp", None)
    if hasattr(session.config, "workerinput") or basetemp is None:
        return
    left = leftovers.killed(basetemp)
    if not left:
        return
    keep = leftovers.keepers(left)
    roots = {c.partition("--root ")[2].split()[0] for c in (x["cmd"] for x in keep) if "--root " in c}
    tests = sorted({t for r in roots for t in _tests_of(r, basetemp)})
    head = (f"{len(left)} process(es) left going under this run's tmp folder ({basetemp}), killed with their groups"
            + (f"; compute workers among them, left by: {', '.join(tests)}" if keep else ""))
    rep = session.config.pluginmanager.get_plugin("terminalreporter")
    if rep:
        rep.write_sep("=", "processes left going", red=bool(keep), yellow=not keep)
        rep.write_line(head)
        rep.write_line(leftovers.said(left))
    else:
        print(head, leftovers.said(left), sep="\n", file=sys.stderr)
    if keep:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


@pytest.fixture(scope="session", autouse=True)
def vm():
    """This run's VictoriaMetrics (``_vm_start``), its URL: every test's record keeps its readings there, each under
    its own ``project`` label (its home's: storage.metrics_project). Named in the environment (ERGOSTAT_METRICS_URL)
    before any other fixture, so a module's fixture, and every process a test starts, writes there too."""
    url = os.environ[VM_ENV]
    _VM["url"] = url
    was = os.environ.get("ERGOSTAT_METRICS_URL")
    os.environ["ERGOSTAT_METRICS_URL"] = url
    try:
        yield url
    finally:
        _VM.pop("url", None)
        if was is None:
            os.environ.pop("ERGOSTAT_METRICS_URL", None)
        else:
            os.environ["ERGOSTAT_METRICS_URL"] = was


def victoria(d: Path):
    """A store of readings in this process's VictoriaMetrics under a project label of its own (a test's stand-alone
    store, beside any Project's)."""
    import uuid

    from ergostat.victoria import Victoria
    Path(d).mkdir(parents=True, exist_ok=True)
    return Victoria(_VM["url"], Path(d), project=f"test-{uuid.uuid4().hex[:10]}")


@pytest.fixture(scope="session", autouse=True)
def session_home(tmp_path_factory):
    """This run's own ergostat home, named before any module's fixture is made: a module's record (``Project`` made in
    a module-scoped fixture, before ``home`` names each test's own) is kept here, never in the owner's ~/.ergostat,
    where a record keyed by a temporary path pytest numbers again would hold an earlier run's events."""
    d = tmp_path_factory.mktemp("session-home")
    was = os.environ.get("ERGOSTAT_HOME")
    os.environ["ERGOSTAT_HOME"] = str(d)
    try:
        yield d
    finally:
        if was is None:
            os.environ.pop("ERGOSTAT_HOME", None)
        else:
            os.environ["ERGOSTAT_HOME"] = was


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch, vm):
    """Each test's own ergostat home, and nothing inherited from an ergostat running these tests: a suite run as a
    block of an engine (the factory's merge queue) inherits its ERGOSTAT_SOCKET, ERGOSTAT_RUN and the rest, and a
    test's CLI would then talk to that engine instead of its own. Its readings go to this process's VictoriaMetrics
    (``vm``), under a project label of this home's alone."""
    for k in [k for k in os.environ if k.startswith("ERGOSTAT_") and k != "ERGOSTAT_FLAGS"]:   # (flags: as collected)
        monkeypatch.delenv(k)
    monkeypatch.setenv("ERGOSTAT_CALL_RETRY", "5")    # a run outliving its test's engine gives up soon (rs-calls)
    monkeypatch.setenv("ERGOSTAT_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("ERGOSTAT_METRICS_URL", vm)
    return tmp_path / "home"


@pytest.fixture
def repo(tmp_path):
    """A repository with the disk model; write more files with repo.write(name, text)."""
    d = tmp_path / "repo"
    d.mkdir()
    (d / "ergostat.toml").write_text(DISK)

    class Repo:
        path = d

        def write(self, name, text):
            p = d / name
            p.write_text(textwrap.dedent(text))
            return p
    return Repo()


@pytest.fixture
def project(repo):
    from ergostat import model
    from ergostat.store import Project
    return Project(model.load(repo.path))


def here() -> Path:
    return Path(__file__).parent


_FACTORY_READ: set = set()     # (record, VictoriaMetrics) whose readings this process has made sure of


class FactoryState:
    """scripts/factory_fixture.py's state directory: ``model`` (the repository), ``home`` (its ERGOSTAT_HOME),
    ``record`` (its state directory), ``stats`` (what the script said it wrote), ``digests`` (each record file's
    sha256 as built), ``project()``, and ``serve()``: a page server on it, a context manager giving its URL."""

    def __init__(self, out: Path, stats: dict, digests: dict | None = None):
        import hashlib
        self.model, self.home, self.record, self.stats = out / "model", out / "home", Path(stats["record"]), stats
        self.digests = digests if digests is not None else {
            str(f.relative_to(self.record)): hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sorted(self.record.rglob("*")) if f.is_file() and f.name != "repo.json"}

    def loaded(self):
        """Its model, without the extreme-conditions findings (``Model.problems``' late ones). Its record is opened at a
        directory of its own, not the home's, so the extremes cache finds no state directory to hand those to a
        low-priority process, and the first read of the model's problems (the status) would run them in a thread of
        this process: a minute of CPU past the test, which starves the next tests on this worker of the GIL (a query
        bounded in time then runs past its bound)."""
        from ergostat import model
        m = model.load(self.model)
        m.problems = list(m._problems or [])
        return m

    def project(self):
        from ergostat.store import Project
        p = Project(self.loaded(), self.record, note=False)
        self.readings(p)
        return p

    def readings(self, p) -> None:
        """Its readings in this process's VictoriaMetrics (the build wrote them to its builder's: under xdist, maybe
        another worker's), written once a process from what the build kept (readings.json.gz)."""
        key = (str(self.record), _VM.get("url"))
        if key in _FACTORY_READ or not (self.model.parent / "readings.json.gz").exists():
            return
        import gzip
        if p.measurements.first_time() is None:
            rows = json.loads(gzip.decompress((self.model.parent / "readings.json.gz").read_bytes()))
            p.measurements.add_many([tuple(r) for r in rows])
        _FACTORY_READ.add(key)

    @contextlib.contextmanager
    def serve(self):
        from http.server import ThreadingHTTPServer

        from ergostat.web.server import handler
        srv = ThreadingHTTPServer(("127.0.0.1", 0), handler(self.project()))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{srv.server_address[1]}"
        finally:
            srv.shutdown()
            srv.server_close()


_SCRATCH: list = []


def scratch_dir() -> Path:
    """A temporary folder for a helper that has no ``tmp_path``, removed when this process ends (never left in the
    system's temporary folder, as a bare ``tempfile.mkdtemp()`` is)."""
    t = tempfile.TemporaryDirectory(prefix="ergostat-tests-scratch-", ignore_cleanup_errors=True)
    _SCRATCH.append(t)                    # (kept: its finalizer removes it at exit, not as soon as it is collected)
    return Path(t.name)


def clean_env(**more: str) -> dict:
    """This process's environment without what an ergostat running the suite gave it (its socket, run, home: as the
    ``home`` fixture clears for a test), but the watchdog's tag; a session fixture is set up before ``home`` runs."""
    return {**{k: v for k, v in os.environ.items() if not k.startswith("ERGOSTAT_") or k == "ERGOSTAT_SUITE_WATCH"},
            **({"ERGOSTAT_METRICS_URL": _VM["url"]} if "url" in _VM else {}),
            **({"ERGOSTAT_HOME": os.environ["ERGOSTAT_HOME"]} if os.environ.get("ERGOSTAT_HOME") else {}),  # (this run's)
            **more}


def build_factory_state(out: Path, *args: str) -> dict:
    got = subprocess.run([sys.executable, str(here().parent / "scripts/factory_fixture.py"), str(out), *args],
                         check=True, capture_output=True, text=True, timeout=900, env=clean_env())
    return json.loads(got.stdout)


@pytest.fixture(scope="session")
def factory_state(request, tmp_path_factory, vm) -> FactoryState:
    """A factory-size state directory (seed 1, its record ending at this hour; tests/README.md), built once a run: under
    xdist by the first worker to ask, in the run's own temporary root, while the others wait on its lock, so a parallel
    run holds one copy, not one a worker. Its digests are taken as built. Skipped under a ``-m fast`` run."""
    if "fast" in (request.config.getoption("markexpr") or ""):
        pytest.skip("the factory-size state directory is not built in a -m fast run")
    root = tmp_path_factory.getbasetemp()
    root = root.parent if os.environ.get("PYTEST_XDIST_WORKER") else root     # (a worker's is <run's root>/<worker id>)
    said = root / "factory-state.json"
    with open(root / "factory-state.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)                    # (let go as the file closes, the build failed or not)
        if not said.exists():
            out = Path(tempfile.mkdtemp(prefix="factory-", dir=root)) / "state"
            built = FactoryState(out, build_factory_state(out, "--seed", "1", "--end", str(int(time.time()) // 3600 * 3600)))
            said.write_text(json.dumps({"out": str(out), "stats": built.stats, "digests": built.digests}))
        got = json.loads(said.read_text())
    return FactoryState(Path(got["out"]), got["stats"], got["digests"])
