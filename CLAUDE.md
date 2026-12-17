# Rules for working on ergostat

> **Setting up ergostat for someone, rather than changing ergostat itself?** Read
> [docs/AGENT-GUIDE.md](docs/AGENT-GUIDE.md) first: how to turn the work a person describes into a model
> that runs and is the right shape, how to check it, and how to look at its diagrams before you call it
> done. Then [docs/MODELLING-WELL.md](docs/MODELLING-WELL.md): the craft that makes each of the three diagrams
> (Dynamics, Blocks, Process) look as a professional in its discipline would draw it. The rest of this file is for
> changing ergostat's own code.

Ergostat keeps work going. It is a tool for drawing a control-system boundary around whatever
someone wants to keep working, and for designing, seeing and running the control system inside it.
The settled terms are in `NOTES.md`; read it first.

The design as built is `docs/DESIGN.md`; the CLI review rounds are in
`docs/cli-rounds.md`. Build only what the owner asks for. A question about what a user would want
first is a discussion, not a request to build it.

## Invariants

These must not be broken without the owner's agreement, recorded in `NOTES.md` and said in the
commit.

1. **Work, not tasks.** Ergostat knows work: change in the world over time, seen as stocks and
   flows. It has no concept of task, ticket, issue or job, ships no unit of work, and treats none
   specially. Users build their own units of work as items.
2. **Three roles.** The control system is made of **sensors** (measure, never act),
   **controllers** (decide, to hold a setpoint) and **valves** (act). Nothing changes the world
   outside ergostat except through a valve.
3. **Agents fill roles; they are not roles.** An agent is whatever acts on the owner's behalf: a
   person, an AI agent, a narrow AI agent, a decision, a program or a rule. One agent may fill many
   roles. Filling a role never changes the role. Adding a role is designing the system, done by the
   owner or by the Supervisor on their behalf.
4. **Every agent shows its rung.** Never just "agent": always its kind (person, AI, narrow AI,
   decision, program, rule). A role whose agent is gone is retired, and that is shown as a success.
5. **The refactor path is the expected direction.** Roles start with the universal AI agent and
   move down the ladder, toward programs, rules and finally no work at all. The design must make
   each step visible and possible.
6. **Every agent is held to the same discipline**: measured, bounded, and acting only through
   valves the owner grants, whether it is a person or an AI.
7. **Disturbances are modelled.** A disturbance is an input no valve controls, measured or
   estimated. A residual (what the model fails to explain) is evidence, never silently ignored.
8. **One control system.** The diagram is one system that can be panned, zoomed and grouped.
   Disconnected parts are found by graph analysis, never separated by declaration.
9. **The diagram is primary.** Control-theory diagrams are a first-class part of the product, not
   an export. Everything else supports them.
10. **Events and metrics are kept apart.** Events (what happened: append-only, never edited) and
    metrics (time series: many, cheap) live in separate stores. Items are folds of events by id,
    rebuilt from the record.
11. **Defined and inferred stay distinguishable.** Everything in the model says whether it was
    declared or inferred from data, so that discovery can be added later without rewriting what
    people declared.
12. **Ergostat adds nothing of its own accord.** No built-in agents, no built-in units of work, no
    roles it was not asked for. An empty install runs nothing.
13. **It looks like a textbook.** Every page and diagram looks as a professional system dynamics,
    control or process engineer would see it in a textbook (`docs/DESIGN.md` §8.1): stocks and flows
    as in Sterman and Vensim, block diagrams monochrome with the functions in the blocks as in
    Åström and Murray, Tufte's data-ink. Flat and greyscale; hue is reserved: red with the word for
    off, amber for a warning, nothing for fine, the blue accent for interaction only, never data.
    Chart lines are ink. No chips, pills, badges, status dots, cards, shadows or coloured stripes.
    Read §8.1 before any UI or mockup work, not only the colour tokens.
14. **Solved, not composed.** Where ergostat uses a solver (today: what a page shows and where, by
    the page solver), we never aim it at a particular result. We give it the right information: facts
    about each candidate (its data and how full it is, the forms and sizes it can take, its scope in
    the model, what a reader can do with it), hard constraints, and objectives (preferences with
    weights). The method that solves them (exact search, local search, gradients, SAT, an anytime
    approximation) is abstracted and replaceable. When an outcome is wrong, fix what the solver was
    given (a missing or wrong fact, constraint or objective), or the model the facts come from;
    never a special case, a pinned position or a hand-built page that forces the answer. Everything
    in a page's YAML is a preference the solver may weigh. This is to pages what the Design Bible is
    to components. **Our work** is the inputs (the right facts, the solver's variables) and the
    rules (flexible, general rules of good design and good experience). **What we want** is an
    outcome that looks good, and that is all we can verify: we look at what it solved, and when it
    doesn't look good we trace it back to a fact, a rule or the model, and fix that.
    **The rules are mostly fixed.** A solver's rule set (the page solver's terms and hard
    constraints, `docs/SOLVER-RULES.md`) is few, general and reusable: what we expect of any good
    page, never if/then behaviour for the case in front of you. Like the Design Bible, a new or
    changed rule is a written proposal, reviewed by someone else and decided by the owner; until
    then it ships off by default, marked proposed. Facts (inputs) are added freely; rules are not.
    The solver does the work, not us.
    **It is a real constraint solver**: the page's panel specifications are variables it solves for under
    constraints, with an off-the-shelf solver, never hand-written search over summed scores; "why not" is
    answered by what made the alternative unsatisfiable.
15. **A query is a slice until `as`.** In the model query language: (1) every step takes a slice and
    returns a slice, narrowed or with readings added; no step changes the shape. (2) Every slice renders in every
    `| as X`: a rendering draws what it can of the slice and says when that is little or nothing; it never refuses.
    (3) Every name a rendering shows (a kind, a part, a relation, a state, a field) is usable as a step, and clicking
    it appends that step. (4) A rendering's options are offered by the page as choices, never something the user
    must know to type. The aim: almost any query a person writes is valid and tells them what the slice holds and
    what they can do next. Judge every change to the language by these four rules, not by the case in front of you.
    **The language's principles** (owner, 2026-12-16, after an audit found 33 places where the old engine answered
    something other than what was asked): (5) narrowing keeps what passes, and more filters never mean more content;
    only an explicit `follow` widens. (6) A thing's contents come with it (a materialization's states, items, events);
    things related to it come only by `follow REL`, and are shown at the boundary as cut relations with names and
    counts; no radius. (7) Exact by default: no sampling, hidden caps or arbitrary limits; a bound exists only as part
    of the query and is shown; no number is computed from cut data. (8) One time window per query, applied the same
    way to every kind. (9) Formal semantics first: the data is a typed temporal graph, every step a defined function,
    graph operations by standard algorithms, and an executable reference the engine is tested against. (10) The slice
    picture is the main output: one visual, at-a-glance picture of the whole slice (containment, relations, volume,
    time, what each step cut); `as` is optional, and text tables are not the default. (11) A small hand-written core;
    the vocabulary is generated from the metamodel (one plural noun per kind, with optional names). (12) Reflective:
    the metamodel is queried with the same language (`meta`). The new engine takes nothing from the old one's
    semantics or algorithms; the stored data is the ground truth.

## Words

Use the terms in `NOTES.md` and no others for the same things: work, item, sensor, controller,
valve, disturbance, residual, agent, rung, retired, owner, Supervisor, materialization (a fold of events; a
"projection" is only the model run forward in time). Never "task", "worker" or "machine" for these.

## The page

- **Every page is a dashboard of panel kinds.** Anything shown on a page is a panel kind, usable on any dashboard,
  placed on a default dashboard, editable in place. A new page is new panel kinds plus a default dashboard of them.
  Never hand-build a page, a header or a page section outside the panel system (owner, 2026-11-28: said twice).
  Brief every agent that touches the page with this rule.
- **A panel is a query and a rendering.** The query (PromQL or SQL) makes the data set; a small set of general
  renderings (table, stat, time series, bars/histogram, state graph, ...) draws it, configured by options. Most work
  is choosing a panel and configuring it, not writing React. A new panel kind (a custom one, or a composition) is a
  hard, deliberate decision: reuse and configure first (owner, 2026-11-29).
- **The Design Bible** ([docs/DESIGN-BIBLE.md](docs/DESIGN-BIBLE.md); adopted 2026-11-29) is the fixed list of data
  shapes and the renderings (components) that draw them, and which renderings each shape allows. A component draws
  data of a shape, configured by options; it never fetches its own data. For an agent:
  - **Before any UI change, read it**: find the shape the data has and a component that draws it.
  - **Configure, don't code:** a use is a query (a model query first; SQL, PromQL or the events language for the edge cases), a component and its options, in YAML. A new option
    on a component is ordinary reviewed code; a new `.tsx` under `components/`, or an endpoint a panel would call,
    means stop (its section 4.2).
  - **Never add a component or a shape yourself.** If none fits, stop and propose it to the owner; an addition is
    written up, reviewed by someone else and decided by the owner (its section 4.4). Chart families ergostat had
    before (git history, 2026-11-22) are ported back, not redesigned.
- **Designing a page or a page design** (a set of default pages): from a user story (docs/stories/) to a text mockup
  naming each box's component and query, approved by the owner; then the page as configuration only, an owner's
  dashboard in YAML or a design's dashboards in `ergostat/web/ui/src/lib/designs/*.json`; model queries first, SQL or
  PromQL only where the model query cannot say it (and say why); then `check`, and the page seen live on a copy of
  `examples/aws-sim` with AI off, screenshotted at 1280 wide in light and dark beside the mockup. How, in full:
  [docs/DESIGNING-PAGES.md](docs/DESIGNING-PAGES.md); the components: [docs/DESIGN-BIBLE.md](docs/DESIGN-BIBLE.md);
  the model query: [docs/bible/proposals/model-query.md](docs/bible/proposals/model-query.md).
- **What the owner cares about is an object**: a materialization folded from events, with a page, a history, and a query on
  the Events page. Not a JSON file, a log line, an in-memory table, or a view stitched from several stores; not one
  thing split across several materializations the owner must cross-reference.
- **"For you" is decisions** the owner answers on the page (the Inbox). Faults, status and "not measurable yet" are
  kept apart, and something that is not broken is never shown as failing. A goal that stays off says where its loop
  is stuck.

## Working here

- Python 3.12+, `uv`, the standard library only at runtime; the unit suite before every commit. Lint and style are
  not checked or reviewed (owner, 2026-11-23): the factory's build sessions format and fix with a pre-commit hook.
- **Testing.** Both suites run in parallel (pytest-xdist), under the watchdog (`scripts/suite_watch.py`: kills the run
  past 1,500 threads or 6 GB, and one worker past 2 GB), one suite at a time, never both at once:
  - unit (about 2 min; 12 serial): `uv run python scripts/suite_watch.py -- uv run python -m pytest -q -n 8 --dist worksteal`
  - browser (the page's smoke suite: each page renders with no page errors): `uv run python scripts/suite_watch.py --
    uv run --with playwright==1.63.0 python -m pytest -q -n 4 --dist worksteal tests/test_react_pages.py`
  - the page is the React app in `ergostat/web/ui` (its README.md): `npm run build` there writes the committed build
    in `ergostat/web/static/app`, and `npm run check` (tsc) must be clean.
  - the serial fallback (a test that fails only in parallel, or a busy machine): the same without `-n ... --dist
    worksteal`, e.g. `uv run python -m pytest -q`.

  Don't raise the worker counts: 8 and 4 are what stays under the limits (measured in
  `docs/roadmap/overnight/fastsuite.md`). A test of 10 s or more is marked `@pytest.mark.slow`, so a parallel run
  starts it first. A test that fails only in parallel is first looked at as a race (in the test or in ergostat)
  and fixed; one whose time bound holds only on a quiet machine is marked `@pytest.mark.serial`: the parallel run (`--dist
  worksteal`) holds the serial tests back until the rest are done, then runs them one at a time on one worker
  (tests/conftest.py). Never raise a time bound to pass under load.
  A definition whose acceptance is a repeated or loaded measurement (say "30 loaded runs of `-n 8 tests/x.py`") names
  it plainly. A factory session neither runs it nor works around that: it says "not run here". The factory runs it on
  the branch head with `python3 dev/bin/manage.py measure-runs gap/NAME --runs 30 --load 4 --tests "-n 8 tests/x.py"`
  (dev/README.md, *The pipeline manager*). The coordinator runs that by hand. When the pipeline manager calls it, it is
  asked in the inbox (`manager-measure`). The approval starts it detached, outside the manager's 1 h block, and the
  approver does not wait for it.
- **The container.** When Docker is up, heavy work runs inside it, under hard limits the kernel enforces (4096
  processes and threads, 12 GB, half the CPUs, no network but localhost): `scripts/in_container.sh CMD ...`, e.g.
  `scripts/in_container.sh uv run python scripts/suite_watch.py -- uv run python -m pytest -q -n 8 --dist worksteal`
  (docs/DEVELOPMENT.md has every standard run). **Preferred** there: the benchmarks (`scale_bench`, `latency_bench`,
  `daemon_bench`, `loadtest`), load and soak tests, the unit and browser suites
  (the benchmarks are documented but not yet measured inside). The Linux sandbox's tests need
  `scripts/in_container.sh --sandbox` (Docker's syscall filter off, for bwrap; only for them). On Linux no test is
  expected to fail: a failure there is real. **When Docker is down:** the same commands on the host, under `scripts/suite_watch.py`
  as always. **On the host only:** the macOS sandbox tests (`tests/test_sandbox_attacks.py` exercises `sandbox-exec`
  only on macOS; run it on both when the sandbox changes), and anything that needs the owner's real credentials or
  services. This Mac has kernel-panicked three times from development work (two thread exhaustions in benchmarks,
  one `sandbox-exec` profile bug); the watchdog alone is not a hard limit. The container limits resources; it is
  not a security boundary (docs/DEVELOPMENT.md).
- The repository is on GitHub (danroblewis/ergostat); main must always work, since people install from it.
- An ad-hoc run (a script, a snippet, a live check of a model or example) sets `ERGOSTAT_HOME` to a temporary folder
  and starts its own VictoriaMetrics on another port: never the owner's real `~/.ergostat`, and never the owner's
  VictoriaMetrics at 127.0.0.1:8428 (owner, 2026-12-03, after test projects and readings leaked into both).
- Never write an employer's names (systems, services, metrics, labels, ticket types, people) into
  tracked files; use generic stand-ins.
- Commit only when the owner asks. End commit messages with
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
