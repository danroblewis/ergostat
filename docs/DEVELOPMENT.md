# Developing ergostat in a container

Heavy development work (the benchmarks, load tests, the Linux sandbox tests, and preferably
the routine suites) runs in a Docker container with hard limits, so a runaway test exhausts a Linux VM and not
your computer's kernel. On macOS this matters: this project's load benchmarks have kernel-panicked a Mac twice by
thread exhaustion (about 14,000 threads), and the watchdog (`scripts/suite_watch.py`), being a process on the same
kernel, can be outrun. Inside the container the kernel itself refuses the 4,097th process or thread.

## What you need

Docker (on macOS, Docker Desktop with its engine running). The first run builds the image (`Dockerfile`, a few
minutes); later runs reuse it and rebuild only when `pyproject.toml`, `uv.lock` or the `Dockerfile` change.

## Running a command

```sh
scripts/in_container.sh CMD ...
```

runs `CMD` in the `dev` service (`compose.yaml`) with this checkout, or any worktree, at `/work`:

| Limit | Default | Change with |
|---|---|---|
| processes and threads (`pids_limit`) | 4096 | `ERGOSTAT_PIDS` |
| memory, no swap beyond it | 12g | `ERGOSTAT_MEM` |
| CPUs | half the computer's, at most the Docker VM's | `ERGOSTAT_CPUS` |
| `/tmp` (a tmpfs, counted as memory) | 4g | `ERGOSTAT_TMP` |
| network | none: only the loopback device | `--net` |

A passed test's `tmp_path` is removed as it ends (pyproject.toml, `tmp_path_retention_policy`), and a module fixture's `tmp_path_factory` directories as its module ends (tests/conftest.py): the full suite's `/tmp` peaked at about 0.55 GB that way, against 3.85 GB of the 4 GB when every test's was kept to the session's end.

An init process reaps whatever a test leaves behind, and the container is removed when the command ends.
`ERGOSTAT_WORK=DIR` mounts another checkout or worktree; a worktree's git directory is mounted at its own path,
so git works inside. `--print` shows the command without running it. You run inside as your own uid; as root
(`ERGOSTAT_UID=0`, or uid 0 outside), the container runs as uid 1000 instead, an ordinary user all the same.

`--sandbox` uses the `sandbox` service instead: the same, with Docker's syscall filter (seccomp) and its masked
`/proc` paths turned off, which bubblewrap needs for its namespaces. Use it only for the Linux sandbox's tests; in
the ordinary service those tests skip, saying so.

**The container limits resources; it is not a security boundary.** Your checkout and its git directory are
mounted read-write, so whatever a command inside writes there (a git hook, a `.git/config` setting, a script in
the tree) runs on your computer the next time you use git or the file. Run nothing inside that you would not run
on your computer.

The image holds Python 3.12, uv, the locked dependencies (in `/opt/venv`, not your checkout's `.venv`),
Playwright 1.63.0 with Chromium, git, zsh and bubblewrap, and runs as an ordinary user. It holds no secrets: the
build sees only `pyproject.toml` and `uv.lock`. Without a network, `uv` works from the image's cache
(`UV_OFFLINE=1`), so a dependency added to `uv.lock` needs the image rebuilt, which the script does.

## The standard runs

```sh
# the unit suite
scripts/in_container.sh uv run python scripts/suite_watch.py -- uv run python -m pytest -q -n 8 --dist worksteal
# the browser suite (the page's smoke tests: each page renders with no page errors)
scripts/in_container.sh uv run python scripts/suite_watch.py -- uv run --with playwright==1.63.0 python -m pytest -q \
    -n 4 --dist worksteal tests/test_react_pages.py
# the benchmarks (results under .out/, which git ignores)
scripts/in_container.sh uv run python scripts/scale_bench.py check 10 100 300 1000 --work /work/.out/scale
scripts/in_container.sh uv run python scripts/latency_bench.py synth 1 50 100 500 --label container
scripts/in_container.sh uv run python scripts/daemon_bench.py 20 170 --mode daemon --minutes 6.5 --work /work/.out/daemon
# the Linux sandbox's attack suite (bubblewrap; needs --sandbox)
scripts/in_container.sh --sandbox uv run python -m pytest -q tests/test_sandbox_attacks.py
```

The end-to-end modelling bench (a case run live, then what got written into its model scored against the truth) runs
on the host, not here, since long container runs corrupt SQLite on the mounted folder:
`uv run python research/materialization-inference/bench/e2e/e2e.py run farm --live 20` (its README.md).

In the unit suite's parallel run, the tests marked `slow` start first, one at the head of each worker's share, and
the tests marked `serial` (a time bound that holds only on a quiet machine) wait until everything else has run, then
run one at a time on one worker while the others finish their last test and stop (tests/conftest.py, `_SerialLast`).
It is still the one command and one result; under a `--dist` other than `worksteal`, a serial test instead waits,
holding its worker, for a moment when no other test runs.

Write results under `/work` (here `/work/.out/`) to keep them: everything else in the container, `/tmp` included,
is gone when it ends.

Python's bytecode caches go to `/tmp/pycache` inside (`PYTHONPYCACHEPREFIX`, compose.yaml), never to the
checkout's `__pycache__` folders: the host writes those too, and a run on each side at once once left a truncated
cache ("marshal data too short", every worker failing to collect). Inside, a run compiles afresh (a second or two).

## Measured (2026-11-19)

On the 28-core Mac Studio, Docker Desktop 29.1.2 (a 24-CPU VM), the container at 14 CPUs and 12 GB, with other
agents' suites running on the host (load 3 to 7). Wall times include starting the container (about 1 s; the first
build took 74 s).

| Run | In the container | On the host |
|---|---|---|
| unit, `-n 8` (after the review fixes, same commit both sides) | rc 0: 1682 passed, 34 skipped, 8 xfailed, 2 xpassed; 162 s; peak 378 threads, 1.6 GB | rc 0: 1712 passed, 13 skipped, 1 xfailed; 157 s; peak 371 threads, 2.1 GB |
| browser, `-n 4` | 217 passed, 1 failed (fixed since: `SPLIT_SHOTS`; that test then passed 5 runs of 5), no skips; 565 s; peak 556 threads, 4.1 GB | 200 passed, no skips; 463 s; peak 632 threads, 3.7 GB (\*) |
| `tests/test_sandbox_attacks.py` (`--sandbox`) | 26 passed, 5 failed (bwrap); now 26 passed, 4 xfailed, 1 xpassed | 30 passed, 1 xfailed (seatbelt) |
| after `linuxfix`: unit, `-n 8` | rc 0: 1695 passed, 34 skipped, no xfail; 166 s | rc 0: 1715 passed, 13 skipped, 1 xfailed; 169 s |
| after `linuxfix`: browser, `-n 4`, one file at a time | | rc 0: 180 + 17 + 13 + 8 passed |
| after `linuxfix`: `tests/test_sandbox_attacks.py` | 31 passed (`--sandbox`) | 30 passed, 1 xfailed (in the unit run) |

The unit suite's 1,726 tests are the same on both sides; inside, 20 more skip (the attack suite, without
`--sandbox`); since `linuxfix` nothing is an expected failure on Linux. (\*) The browser suite's host figure is from main
at 214d864, before the rebase brought 18 browser tests: the host stayed busy with the merge
queue's suites, so it was not rerun beside them. Inside, all 218 browser tests ran. Per test the container is about as fast as the host: the unit suite 162 s
against 157 s, the browser suite 2.6 s a test against 2.3 s.

The bind mount is not the bottleneck (the venv and the uv cache live in the image), so there is no named volume.

**The limits hold.** A thread bomb inside (stopped at 10,000 or the first refusal) was refused at 4,094 threads
(`pids.current` 4096 = `pids.max`); a memory bomb under `ERGOSTAT_MEM=2g` was killed by the kernel's OOM killer at
1,792 MB held. The host's threads meanwhile: 2,818 before, 2,856 at the peak, 2,807 after (other agents' suites
were running; nothing of the bomb reached the host).

**No known failures on Linux.** The fifteen the container first found (docs/GAPS.md) are fixed: 9 `[segments]` cases
in `tests/test_store_conformance.py` (the segmented log watched its directory's mtime, which Linux keeps to a jiffy;
it now keeps a layout token), `tests/test_daemons.py::test_daemons_on_the_agents_api` (Debian's `/bin/sh`, dash,
forks where macOS's execs; a daemon's simple command now runs with `exec`), and 5 in `tests/test_sandbox_attacks.py`
that asserted macOS behaviour (each has a Linux form now). A failure in the container is real.

When Docker is down, run the same commands on your computer, without `scripts/in_container.sh`, under
`scripts/suite_watch.py` as always.

## Looking at a running page

`scripts/walk.py` walks a running page in Chromium, the way a person would look at it (start one with `ergostat run`,
as docs/DESIGNING-PAGES.md section 7 does, on a port of its own: never 8790, the owner's):

```sh
# walk it: a JSON list of steps (a file, - for stdin, or the list itself); screenshots into a folder that exists
mkdir -p /tmp/shots
uv run --with playwright==1.63.0 python scripts/walk.py --shots /tmp/shots \
    '[{"goto": "http://127.0.0.1:8801/diagram"}, {"wait": 1500}, {"shot": "diagram.png"}, {"text": "body"}]'
```

`walk.py` runs its steps in one page, its viewport 1440x900 unless `--size WIDTHxHEIGHT` says otherwise. The steps are `goto`, `size`
(`[W, H]`), `dark` (true or false), `wait` (milliseconds or a selector), `click`, `hover`, `fill` (`[SEL, TEXT]`),
`press` (a key, or `[SEL, KEY]`), `scroll` (`[DX, DY]` or a selector), `shot` (a name such as `diagram.png`,
matching `^[a-z0-9][a-z0-9._-]{0,63}\.png$`, written into `--shots`: the viewport, or with `"full": true` the whole
page, however long: ergostat's page scrolls inside its own box, which a full shot unrolls and then puts back) and `text`
(a selector; printed cut at 6,000 characters). A step that fails is printed and the walk goes on. Console errors and
failed requests are printed at the end. The exit code is 0 when every step ran and 2 otherwise. Malformed steps or a
bad shot name are refused with 2 before Chromium starts. Chromium gets no proxy for 127.0.0.1 and localhost; when
`HTTPS_PROXY` is set, it is the proxy for every other host.

## Replaying a recording

Seeing what modelling does live takes the record's own time: the render farm (`examples/modelling3-farm`) needs half an
hour or more before its control loop is written. `ergostat run --replay FILE` runs the whole engine on a virtual clock
instead, with a recording's events in place of the collectors (a program block's daemon, which does not run), and
stops when the recording ends. A sensor's daemon does run (modelling3's sensors are each one, `modelling3 serve`),
and the clock stands still while a reading it was asked for is awaited (`vclock.hold`), as for a child process:

```sh
# a recording: the farm's first hour, at once (farm_stream.py's --record), or any home's world events
python3 examples/modelling3-farm/farm_stream.py --record 60 > /tmp/farm.jsonl
ergostat -C SOMEWHERE event --recording > /tmp/live.jsonl          # every event of its record (--since 2h: the last two hours)

# a copy of the model, its own home and its own VictoriaMetrics (never ~/.ergostat, never 127.0.0.1:8428)
mkdir -p /tmp/farm-replay && cp examples/modelling3-farm/ergostat.yaml /tmp/farm-replay/
victoria-metrics -storageDataPath=/tmp/farm-vm -retentionPeriod=100y -httpListenAddr=127.0.0.1:18429 &
ERGOSTAT_HOME=/tmp/farm-home ERGOSTAT_METRICS_URL=http://127.0.0.1:18429 \
    ergostat -C /tmp/farm-replay run --replay /tmp/farm.jsonl          # --speed 10 instead; --after 30m; --for 20m

# what modelling found and wrote, minute by minute of the record (a live run's home too, to set them side by side)
ERGOSTAT_HOME=/tmp/farm-home python scripts/replay_timeline.py -C /tmp/farm-replay --source farm-feed
```

A recording is JSON lines in time order, `{"at": EPOCH, "event": TYPE, "source": NAME, "item": ID, "data": {...}}`
(`source` and `item` optional). `ergostat event --recording` writes one from a record: the world's events, not
ergostat's own and not those of the blocks the engine runs (a replay makes those again); `--source NAME` keeps one
source. A replay starts from an empty record (a fresh `ERGOSTAT_HOME`, or `ergostat reset --yes`), and deletes the
readings an earlier replay in the same folder left in VictoriaMetrics, which would otherwise be read as its own at the
same simulated times. The replay runs in the foreground with no page (afterwards `ergostat web` on the same home shows what it made),
and its run log ends with the speed it reached: `replay: 652 events recorded, 59.8 simulated minutes in 387s (9x)`.

**The clock** (`ergostat/vclock.py`). The replay starts the command again in a fresh interpreter with
`ERGOSTAT_VCLOCK` set, and ergostat's import installs the clock before anything reads the time: `time.time`,
`time.monotonic`, `time.sleep`, every `threading.Condition` wait (so an `Event`'s, a `queue.Queue`'s, a `Timer`'s, a
`Thread.join`'s) and `time.strftime` with no time all read it. `perf_counter` stays real: it measures how long work
took and bounds searches by wall time.

- `--fast` (the default) never waits. The engine's threads are counted; one is busy unless it waits on the clock. When
  none is busy the clock jumps to the earliest deadline (the next recorded event, a block or sensor due, a trigger, a
  heartbeat, the judge's hold-out windows, the change pipeline's shadow windows, a timeout) and wakes that one waiter
  alone, then waits for quiet again, so a replay is one step at a time, in the same order each time.
- `--speed X` runs X simulated seconds a real second instead: every sleep and wait lasts 1/X as long.
- **Child processes** (the programs blocks and sensors run, as modelling's `${lib} modelling3 ...`) read the same
  time: they inherit `ERGOSTAT_VCLOCK`, the path of a file holding the lead's clock (8 bytes, mapped), and ergostat's
  import makes their `time.time` read it. A thread waiting on a child counts as busy (`vclock.child()` marks a loop that
  polls one, as `stream.follow` does), so under `--fast` a child takes no simulated time and its timeout never runs out.
- **VictoriaMetrics** gets the virtual timestamps (readings carry their time) and PromQL sensors are asked at the
  virtual now. A recording far in the past needs a VictoriaMetrics with a long retention (`-retentionPeriod=100y`).
- **Determinism.** `random` and `uuid.uuid4` are seeded (`--seed N`, default 1; each engine thread draws from a stream
  of its own, named by what it runs, on what and when; a child's from the seed, its arguments and its start time) and
  the replay runs with `PYTHONHASHSEED` pinned. Children still run side by side, as they do live, and those that read
  what another writes in the same moment race as they do live: two replays write the same model, but a step can come
  a pass (10 s) earlier in one than the other. `--serial` runs one child at a time, in the order of their command
  lines, so the same recording, code, seed and folder give the same record event for event (the change ids hash the
  model's path), about three times slower.
- A thread that blocks outside the clock for good (a socket's `accept`, a kqueue) says so with `vclock.apart()`, or it
  would look busy for ever. When nothing moves for 5 real seconds (`ERGOSTAT_VCLOCK_STALL`) while some thread is busy,
  the run log says `vclock: stalled ...` with where each busy thread is, and the clock moves on anyway: that replay is
  then no longer exact, and the place it names wants an `apart()` or a `child()`.

**What replay cannot test**: real-time behaviour. A program that takes 20 s takes none (`--fast`) or its own real
time against a clock X times faster (`--speed`); a timeout that only a slow program meets, a host asleep, a disk or a
network slower than usual, two runs racing in wall time, and an engine restarted mid-run (a restart starts the
replay again) do not happen. Neither do the collectors' daemons, journals, transcripts and remotes, which are the
world's and not read; nor a block that collects from the world on a schedule (its events are in the recording, and it runs again in the
replay: leave it out of the copy of the model). `datetime.now()` and non-Python programs read the real clock.

**How fast**: as fast as the work. Under `--fast` the wall time is what the programs cost: modelling3's sensors read
every 10 s, each a Python process, about a second of work a pass, so the farm replays at about 9 times real time (its
hour in six and a half minutes, on a loaded machine); a model of cheap sensors replays an hour in seconds.

## Feature flags

Work can land switched off. A change declares a flag in `ergostat/flags.json`:

```json
{"items-board": {"on": false, "about": "the Items tab's board layout"}}
```

The code it adds asks `flags.on("items-board")` (`ergostat/flags.py`) before it does anything, so while the flag is
off that path cannot be reached. The tests of that path carry `@pytest.mark.flag("items-board")`, and they are skipped
while the flag is off. Everything else runs as before and shows that the code around the flag still works with it
off. The rules:

- **Off is the default.** A flag is off unless its `on` is `true`. If the file cannot be read or parsed, every flag
  reads as off. A name that is not declared raises `UnknownFlag`, so a typo never decides. A `flag(...)` marker that
  names an undeclared flag stops the test run. The file ships empty: nothing in ergostat is gated.
- **Only unit tests can be flagged.** A `flag(...)` marker on a test that drives a browser (it asks for a `browser`
  or `page` fixture, or its file mentions playwright) stops the test run. The merge queue and the daily browser run
  count any skipped page test as a failure, and no build runs page tests with a branch's flags on, so a flagged
  browser test would be red while its flag is off and would never run before landing. A flagged page or panel lands
  with unit tests of its server side (the answer that shows it, the data it draws); its browser tests come with the
  change that turns the flag on.
- **Turning a flag on is a change of its own, with the full checks.** That change sets `"on": true`, or it removes an
  off flag's declaration together with the guard. The implementor's build (`scripts/affected_tests.py`) then runs the
  whole unit suite instead of the affected tests. The merge queue runs the four browser files whatever
  `[suites] browser_paths` says (`queue.browser_wanted`). A flags file that cannot be read on either side counts as
  turned on.
- **The branch that declares a flag tests it.** Its own build turns its new flags on with `ERGOSTAT_FLAGS=name,...`,
  so its flagged tests run there and are skipped everywhere else. You can do the same by hand:
  `ERGOSTAT_FLAGS=items-board uv run python -m pytest -q tests/test_x.py`. `ERGOSTAT_FLAGS` turns on only flags that
  are already declared. It is for one test run, never for a real instance.
- **Once a flag has been on for a while, remove it.** Take out the guard and the declaration in one change. The flag
  was already on, so this does not count as turning it on.

**When a flag is worth it.** Use one for work that sits apart from everything else: a new page, a new panel, a new
view or export, a new command. Two conditions should both hold. First, the work's own unit tests are slow or many,
so skipping them while the work is unfinished saves real suite time (a page's browser tests wait for the turn-on
change instead). Second, the guard is one `if` at the place where the work is entered (a route, a command, the
server's answer that tells a page to show it), with nothing shared below it. The flags are read in Python only: a
page's scripts see a flag only through what the server sends them. A flag is not worth it:

- on an engine path: the runner, the store, the fold, scheduling, leases, the model compiler, or anything else a
  running instance depends on. There the off path and the on path both matter, and both would need testing.
- for a small change that lands finished in one branch.
- to land work whose own tests fail. A flagged test still has to pass in the build of the branch that declares it.
- when the guard would need more than one `if`. Spreading checks through shared code means testing both branches of
  every check, which costs more than it saves.

While a flag is off, nothing checks its path on main. So the change that turns it on runs the full checks, and the
daily browser run on main is the safety net for the four browser files (none of whose tests can be flagged).

## What stays on your computer

- The macOS sandbox tests: `tests/test_sandbox_attacks.py` tests `sandbox-exec` only on macOS; in the container it
  tests the Linux sandbox (bubblewrap). Run it in both places when the sandbox changes.
- Anything that needs your real credentials or services (an AI agent's sign-in, a real ticket system). Nothing of
  your home folder is in the container, by design.
- Running ergostat for real (`ergostat run` on your projects): the container is for development.
