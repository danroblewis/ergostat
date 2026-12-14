# A system's view is about that system

Proposal, 2026-12-01; decided the same day (*The owner's decisions*, below), phases 1 to 3 built. It answers the owner's request of 2026-12-01: the top-level diagram, and
the page when a system is chosen, should be about that system first, at every level of the tree, with each subsystem
showing its parent only what crosses between them and what it says represents it, while the math stays one flat
model. The inputs are an audit of the code (every claim below was checked against `main` at 086d216b1) and a survey
of the textbook practice. The sources in §2 are cited from memory and were not fetched, so check chapters before
quoting them.

## The owner's decisions (2026-12-01)

The owner answered §5's questions; phases 1 to 3 are built on these, phase 4 waits.

1. **A system's view is what it contains plus one box (or row) per child: yes.** `$system` changes meaning (phase 2).
2. **What a subsystem exposes is the subsystem's: its `show:` alone.** *"The subsystem, that makes more sense, a
   subsystem knows the most about it; the parent system can show what parts of the subsystem it cares about by using
   it in flows and goals."* The parent's interest is said structurally: a parent's flow, goal, sensor or block that
   reads a child's part brings it into the parent (an edge, `scope.py`), already shown there. No separate list on the
   parent.
3. **`modelling` is one closed box on the top-level diagrams: yes.** Dashed as upkeep, drawn last; its measures only
   when the model writes its `show:`.
4. **A stuck goal below percolates up only when the parent depends on it** (changed from the proposal, which had every
   stuck goal on every ancestor). The owner: *"it makes sense for stuck goals to be percolated up, but for goals that
   are working just fine, no. Also, if a goal is failing but the parent system is working fine by its own means of
   determining availability / success, then why would I need to see the stuck goal in the parent system? ... This is
   like alerting in SRE: if a service has pods that crash every 12 hours, but the service is otherwise healthy, it's an
   issue but not one we need to fix urgently ... showing it on the subsystem pages is the equivalent of sending that
   alert to the developer team, and showing it on the parent system is having it go to SRE."* So a child's goal is a
   row in a parent's goal table and attention only when the parent's own definition of correct depends on it: today,
   when an edge brings it into the parent (a parent's goal on the child's part, a parent's block that reads or sets it,
   a flow across: §3.2's crossings), or when it crosses into the parent's own loops. Otherwise it stays on its own
   system's pages, and its box in the parent says only a quiet count in the child's own words ("1 goal stuck inside"),
   in ink, never as the parent failing. Met goals never percolate. §2's principle 2 and §3.4 are rewritten below.
   - **A declared dependency: the owner said yes (2026-12-01), built on systems** (*As built*, below). As proposed: the smallest syntax that is not a crossing is a
     system's `needs:`, a list of goals inside it its definition of correct includes, for a goal the parent has no
     part of its own to hang on:

     ```yaml
     systems:
       shop:
         needs: [goal.checkout-latency]      # a goal of a subsystem: shop is not correct while it is stuck
     needs: [goal.sessions-running-held]     # the top level's, written at the top of the model
     ```

     Each named goal is then in the parent by an edge like any other (`scope.py`: "shop needs goal checkout-latency"),
     so it is a row of the parent's goal table, in its attention, and counted in its box's state, with no other code.
     A goal named that is not inside the system is a finding. Until the owner says yes, a parent depends on a child's
     goal only through a crossing: a goal of the parent's own on the child's exposed part (`stock: sessions-running`)
     is the way to say it today.
5. **Whether modelling drafts a chain `within:` the materialization's system** (§5's question 4) is the other builder's,
   who is making modelling nest materializations into systems. The views here work at any depth either way.

## 1. The problem

Your top level holds your own parts, `modelling` (ergostat's own, a `once` template) and `sessions` (a chain modelling
drafted from the `session` materialization). Every page at the top level is dominated by the two subsystems. Three things
cause this.

**"This system" means two different things.** The hiding rule you designed on 2026-11-26
(`docs/roadmap/systems-and-materializations.md`) exists and works: `ergostat/spec/scope.py` says a system contains what it
defines, plus whatever an edge carries across its boundary, and "what stays inside a subsystem is not in its parent".
On `examples/aws-sim` the top level contains 13 things and none of `modelling`'s 103. But only some panels use it
(`all | where ... scope = $system`: the stock and flow charts, runs, the Agents page). Most start with `$system | ...`,
and that start ignores `scope.py`:

- at the top level `$system` is `""`, read as **everything** (`modelquery/answer.py:48-50`);
- in a system X it is **X and every subsystem at every depth** (`modelquery/select.py:144-147`).

The model-query docs say the opposite ("its members and what it contains", `docs/bible/proposals/model-query.md:151`),
and so does SPEC (`docs/SPEC.md:2174`, `scope = $system`).

**One surface had your rule and lost it.** On 2026-11-26 (7d00d83ca) the Overview's and the Goals page's goals were
the system's own and its crossings. On 2026-11-30, usersim round 6 (eaedce1d9) widened both to `$system | where kind =
goal`, "the system's and those it contains". That is the regression you remembered. Today, at the top level, every
goal of `modelling` and `sessions` is a row on your Overview.

**The diagrams open the wrong box.** `fold.default_open` (`fold.py:53-71`) opens a subsystem that is "alone at its
level", because "a box with nothing beside it says nothing". It counts only sibling systems: `modelling` is not
counted (a `once` template), so `sessions` is alone and starts open, although your top level has parts of its own
beside it. Blocks uses the same rule (`blockdiagram.py:1367`). The Process view picks materializations by a third notion
of a system (`process.kinds_of`, from `spec/item_systems.py`), so at the top level it draws every materialization,
`modelling`'s included.

The rest of the leaks, from the audit, in `ergostat/web/ui/src/lib/designs/current.json`:

| Panel (line) | Query today | Leaks a subsystem's inside |
|---|---|---|
| Overview goals (29), Goals page goals (817), Diagrams goals (599) | `$system \| where kind = goal` | yes, every goal at every depth |
| Overview materializations (199) | `$system \| ... \| drop where name = session` | yes; the `session` line is a hand patch |
| Overview Dynamics (285), Blocks (296) | `$system \| drop where internal \| as ...` | `sessions` opened; `modelling` dropped by a special flag |
| Overview Process (307) | `$system \| as process` | yes, every materialization |
| Diagrams page (538), loops (560) | `$system \| as ...` | `sessions` opened, every loop listed |
| Goals page attention (730) | `$system \| attention` | everything at the top level |

And one thing was lost outright: the closed module's measures (name, value, sparkline; `SPEC.md:914-930`, built
2026-11-23). The server still sends them (`fold.py:195-210`); the React box draws its name, description, ports,
Open/Into and an outline for its worst goal state (`fold.py:214`, `components/diagram/Dynamics.tsx:181-207`), but no
measure. So a closed box says little about how its system is doing, which pushes the page to open it.

The math is already flat: `simulate`, `fit`, `residuals`, `dominance`, `judge` and `coherence` know nothing of
systems. Nothing there needs to change.

## 2. Why do it

**Understanding at a glance.** Your measure of a page is how quickly it is understood. A page about the top level
that is mostly `modelling`'s and `sessions`' rows and boxes is a page about something else. The fix is not a filter
you have to remember to write: it is what "this system" means.

**It is how every discipline the page imitates draws a hierarchy** (invariant 13). In each, hiding is a view over one
model, never a second model:

- *System dynamics.* Sterman's subsystem diagram draws sectors as boxes with only the flows between them, and the
  model boundary chart says what is left out (*Business Dynamics*, ch. 3). Stella's modules are one model under the
  hood, with inputs and outputs as ghosts; Vensim has one model and many views.
- *Control.* In cascade control the outer loop treats the closed inner loop as its plant and needs three things from
  it: its setpoint, its output and how fast it tracks (Seborg et al., *Process Dynamics and Control*, the cascade
  chapter; Åström & Hägglund, *Advanced PID Control*). SPEC already calls such a system an inner loop (`SPEC.md:895`).
- *Hierarchy.* Simon's near-decomposability: a subsystem settles on its own, and the rest sees it only through a few
  aggregates (Simon 1962; Simon & Ando 1961). Beer's viable system model: the same form at every level, attenuated
  reports upward, and an *algedonic* alarm that bypasses the attenuation when something stays out of bounds.
- *Engineering.* Modelica flattens a hierarchical model into one system of equations before it runs; SysML's ports
  and Parnas's modules expose an interface the author designs; SRE exposes a service's SLOs to its users and keeps
  its causes for whoever drills in.

**It was your design, and it regressed.** The rule (`scope.py`), the inner-loop interface (`SPEC.md:882-904`), the
module's measures and `show:` were all built between 2026-11-15 and 2026-11-26. What is missing is that the start, the
default panels and the diagrams' opening rule use them, and one panel went back.

**What it must not break.**

1. *One flat model.* Simulation, fitting, loops and dominance run on the whole graph. A system is a tag and a place in
   the tree, never a boundary in the math. Every number a box shows is computed from the flat run; a reduced model
   (an aggregate stock, a time constant) is an explanation, marked inferred, never what a run uses.
2. *A stuck goal is told to whoever depends on it* (rewritten on the owner's decision 4, 2026-12-01). This is
   symptom-based alerting (Google's *Site Reliability Engineering*, ch. 6, *Monitoring Distributed Systems*: page on
   what users of the service see, send the causes to whoever owns them). A goal is the alert of the system it is in:
   stuck, it is on that system's own pages, its goal table and attention, and the Inbox when it asks a decision. It
   reaches a parent's goal table and attention only when the parent's own definition of correct depends on it (an
   edge brings it in: a parent's goal, flow, sensor or block on the child's part; or (built, while stuck) the
   parent's `needs:`). Beer's *algedonic* signal, the alarm that bypasses the attenuation, becomes exactly that: what
   the parent declared it depends on reaches it, at once, whatever the depth. Everything else below it is never
   hidden, only quiet: the child's box and row say "1 goal stuck inside" in ink, one click from the goal, never drawn
   as the parent failing. Met goals never percolate. "Met" on a parent means its own goals and those it depends on.
3. *Faults, status and unmeasured stay apart.* An unmeasured child is grey, never failing.
4. *Defined and inferred stay apart* (invariant 11). What a subsystem exposes by declaration says so; anything ergostat
   suggests is marked inferred and is never applied silently.
5. *One control system* (invariant 8). Nothing here separates parts by declaration; a box is a fold of the one
   diagram, and opening it shows the same parts.

## 3. The design

Three concepts, all of which exist today.

### 3.1 A system's view: what it contains, and a box for each child

**view(S)** = what S contains by `scope.py` (its own parts, and what crosses into it), plus **one closed box for each
direct subsystem**. That is the meaning of "this system" on every surface, at every level, the top level included.
`all` stays everything. The box of a child C carries C's **interface**, computed from C's own view, so the same rule
recurses all the way down.

**A system with nothing of its own is transparent.** When S defines no stock, flow, auxiliary, goal or block of its
own (collectors, agents, materializations and ancillary parts do not count) and has one child that is not a `once`
template's, a box would say nothing, so view(S) is view(that child), recursively. This is `default_open`'s reason,
made the view's rule rather than only the diagram's. Story 1 needs it: its goals are in `tasks`, within `chirp`,
and `chirp` and the top level define nothing, so `/` and `/chirp` are both about `tasks`, as today.

In the model query, the start `$system` (and `NAME`) gets that meaning: the parts S contains, plus a `system.C` node
for each direct child. "S and everything below it at every depth" stays expressible with what exists today:
`all | where in S`. No new syntax.

### 3.2 What a child shows its parent

A child's interface has four parts, in this order:

1. **Its goals' state, always, quietly.** How many goals inside it, at any depth, are stuck or correcting, said in
   its own words ("1 goal stuck inside: sessions-running-held"), in ink, one click from each. Nobody can hide this, not
   even with `show:`; but it is the child's news, not the parent's state (the owner's decision 4): the box's outline
   and the parent's goal table and attention carry only the goals the parent depends on (2. below).
2. **What crosses**, worked out from the graph, never written: its ports (`SPEC.md:882-893`), and the goals and parts
   an edge carries into the parent (already in the parent's view by 3.1).
3. **What it says represents it**: its `show:` (`SPEC.md:870`), the measures its box shows. Without one, the
   measures its own goals hold, as today. Two small extensions:
   - `show:` may also name a goal (`goal.NAME`) inside the system: its box then shows that goal's measure with its
     setpoint and state, among its measures. This is "which goals the subsystem considers most representative of
     itself". It is what the child says of itself, not what the parent depends on: it puts no row in the parent's
     goal table (the owner's decision 4: a parent depends on a child's goal by a crossing, or its `needs:` if
     accepted).
   - The model may declare any template instance's system to give it `show:`, as it already may for a `once` one
     (`SPEC.md:147`).
4. **What ergostat suggests** (later, phase 4): `explain system.NAME` may list candidates for `show:` (the total held
   across a chain, its throughput, the goal whose loop is slowest), each marked *inferred*, offered and never applied.

**Who chooses.** A system has exactly one parent (`within:` names one), so its box appears in exactly one view: the
parent's. The child's `show:` and "what the parent cares about in its child" are therefore the same list, and one key
is enough. The child's author writes it; the parent's author overrides it by declaring the child's system with its own
`show:`, which is how the model already chooses what `modelling` shows. No separate pull key is proposed (question 2).

### 3.3 How each surface draws a child

| Surface | A child is drawn as | Textbook |
|---|---|---|
| Dynamics | a closed module: name, ports (what crosses, as ghosts at its edge), and its first three `show:` measures each with value and sparkline (the lost SPEC.md:914-930 behaviour, rebuilt in React); its outline the rolled-up state | Sterman's sector, Stella's module |
| Blocks | a closed-loop block: r (its setpoints) in, y (what its goals hold) out, its outline the rolled-up state, and τ, how fast it answers, from its goals' readings (marked inferred). A parent's block that sets a child goal's setpoint is drawn as the cascade it is | Seborg's cascade; blocks-levels.md §5 |
| Process | the child's materializations as one step, named for the system, with the items in it now | a sub-process box |
| Tables | one row per child: name, state (rolled up), the stuck goals named, its `show:` measures | a dashboard's drill-down row |

Every box and row says what it hides, as Sterman's boundary chart does: "inside: 6 stocks, 4 goals, 2 subsystems".

A child that crosses nothing (`modelling` and `sessions` on aws-sim) is still a box, because its goals' state must
reach the parent. Blocks already draws such systems as parallel rows below the coupled ones, upkeep last
(blocks-levels.md §3).

**Opening a box navigates, never edits.** *Into* goes to the child's address, where view(child) is drawn by the same
rule; *Open* unfolds it in place for a look. Neither changes the model or any panel's query. A box starts open only
when the parent has **nothing of its own beside it** (no part defined in the parent, no other non-`once` child), which
is what `default_open`'s own reason says.

### 3.4 Keeping the hiding honest

- **Stuck goals go to whoever depends on them** (the owner's decision 4, replacing "stuck goals surface
  everywhere"). A stuck goal is a row of its own system's goal table and attention, and of every ancestor whose
  definition of correct depends on it (an edge brings it there; its `needs:`, while stuck). Attention is the system's
  contents at every level, the top level's too (it was everything there): `all | attention` is everything. In every
  other ancestor it is a quiet line on the child's box and row ("1 goal stuck inside"), in ink, never the parent's
  outline or a red word. A transparent system (3.1) depends on what it is seen through to: Story 1's `/` and `/chirp`
  list `tasks`' goals. The header's stuck count and the Inbox stay unscoped: they are the owner's, all of them.
- **Faults and unmeasured apart.** The roll-up's state words are goal states; a fault (a sensor failing, a daemon
  down) is the box's fault line, not its state, and unmeasured is grey.
- **A residual when a summary stops explaining** (phase 4). Two checks, each shown on the box as a residual, never
  hidden: a `show:` measure that is an aggregate (a sum of the child's stocks) drifting from the parts it sums; and a
  cascade whose inner loop is not clearly faster than the outer one (τ inner more than a third of τ outer), the
  condition under which treating the child as one block is valid (Kokotović et al., singular perturbation).
- **The parent can always look in.** Any hidden part is one click away (*Into*), and `explain --contains` lists what
  each system holds and why.

### 3.5 `modelling` and `sessions`

`modelling` is a subsystem like any other. At the top level it is one closed box, dashed as upkeep and drawn last; its
outline shows its goals' state (is the model's fit held?). Its measures stay off the box, as SPEC.md:914-930 already
says for upkeep, unless you choose otherwise (question 3). Nothing else of it is on
your top level, by 3.1, not by a special flag: the `internal` drop on the Overview's diagrams becomes unnecessary
(question 3). On `modelling`'s own address its view is its pipeline, drawn in full, by the same rule.

`sessions` is a drafted chain at the top level. At the top level it is one closed box with its goals' state and its
measures; at `/sessions` it is drawn open. The hand patch `drop where name = session` on the Overview's materializations
goes. If the `session` materialization itself is defined at the top level, it stays a top-level row, honestly: it is
yours. Whether drafted chains should be placed `within:` the system their materialization is in is question 4.

## 4. The plan

Each phase ships alone, keeps `main` working, and is checked on a copy of `examples/aws-sim` with a `sessions` chain
declared as `chaindraft` writes it, one top-level stock and goal of the owner's, AI off. Page changes follow
docs/DESIGNING-PAGES.md: seen live, screenshotted at 1280 wide in light and dark.

### Phase 1: the owner's pain (about a day: three small code changes and configuration)

- **The opening rule.** `fold.default_open` (`fold.py:53-71`) opens a lone child only when the parent is transparent
  (3.1: no stock, flow, auxiliary, goal or block defined in it; read from `scope()`, already cached per version of the
  model). Blocks follows (`blockdiagram.py:1367`).
- **`scope = S` sees through a transparent system.** In `modelquery/select.py:297-300`, `scope = S` also holds for what
  the children S opens by that rule contain, so `/` and `/chirp` in Story 1 still list `tasks`' goals, and the panels
  already written with `scope = $system` (charts, runs, Agents) follow too.
- **Attention is the system's at every level** (changed by the owner's decision 4; was "deep at every level"). A
  whole system's attention tests `scope` only (it also admitted every part below, at every depth), and the top
  level's goals do too (it was everything); `all | attention` stays everything. Attention rows get a `system`
  column (today `show system` there is an error).
- **The goal tables** (`current.json` 29, 599, 817): undo eaedce1d9's widening: `$system | where kind = goal and
  scope = $system | ...`, the system's own goals and those an edge brings into it (decision 4: no `or state = stuck`).
- **The materializations table** (199): `all | where kind = materialization and scope = $system | drop where internal | where
  objects | ...`; the `session` patch removed.
- **Docs:** SPEC.md:2174 and model-query.md:151 say what the start does today (every depth); corrected again in phase 2.
- **Tests**, each seen failing on main first: in `tests/test_spec_systems.py`, a top level with its own stock and goal,
  a drafted `sessions` system and `modelling` opens nothing, and one with nothing of its own and one system still opens
  it. On the aws-sim copy: the top level's goal table and attention hold the top-level goal and not a goal made stuck
  in `sessions` (decision 4), nor `modelling`'s; with a top-level goal on `sessions`' stock, that goal is there; at
  `sessions` they hold `sessions`' goals; a goal stuck two levels down is in its own system's attention and not the
  middle system's (tests/test_hierarchical_views.py). On `tests/fixtures/story1`: `/` and `/chirp` list both
  of `tasks`' goals, as today, and the story's named tests pass. Then the unit and browser suites.

### Phase 2: one meaning of "this system" (two to three days)

- **The start:** `_start` (`answer.py:45-56`) and `start_parts` (`select.py:144-147`) return view(S): `scope.py`'s
  containment, through transparent systems, plus a `system.C` node per direct child; `""` the top level's, not
  everything.
- **`system` rows** gain `state` (worst first, `fold.WORST`), `stuck` (the stuck goals below, each with where its loop
  is stuck and a link), `inside` (the boundary line's counts) and `measures` (its `show:`), in `modelquery/rows.py`.
- **The surfaces that pick their own parts** follow it: Blocks rows (`control.loop_rows`,
  `modelquery/control.py:235-243`) and Process (`process.kinds_of`, `process.py:56-69`, and `web/server.py:_process`:
  a child's materializations as one step).
- **Every query that starts with a system**, not only the ones listed in §1: in `current.json`, the goal tables become
  `$system | where kind in (goal, system) | ...` (a row a child); costs (100-147) `all | where in $system | costs`
  (costs add up); ergostat's own materializations (209), which are in no system, `all | where kind = materialization and name in
  (...)`; budgets (131) and the Diagrams materializations (638) checked. The same pass over the designs `v1`-`v5.json`
  (1 to 10 goal queries each), so none changes meaning unseen.
- **Owners' dashboards:** `check` notes, once, each owner panel that starts with a system and filters nothing by
  `scope`, giving the `all | where in NAME` form that keeps today's answer.
- **Docs:** SPEC §4a (*What a system contains*: the view of a system), SPEC.md:2174-2177 (the top-level Diagrams page
  "draws everything"), model-query.md:151 and §5.5.
- **Tests:** for every example and every system, the start's parts equal `explain --contains` for it (through
  transparent systems) plus its direct children, computed in the test; phase 1's tests pass with the new queries;
  Process at the top level of the aws-sim copy has no `modelling` materialization and `sessions` as one step; the Blocks
  rows at the top level are its own and crossing goals; every built story's named tests pass.

### Phase 3: the box says how its system is doing (about two days)

- Dynamics' module draws its measures again (`components/diagram/Dynamics.tsx:181-207`, from the `measures` the
  server sends, `fold.py:195-210`), as `SPEC.md:914-930` already specifies; an existing option on the existing
  diagram component, not a new component. Its outline already shows the rolled-up state; it adds its "inside" line.
- Blocks: blocks-levels.md §5 (a closed block's r, y and status), plus τ written in the block, marked inferred.
- `show:` accepts `goal.NAME` (`spec/ir.py:1479`, `fold.py:199-206`, checked as today's `show:` parts are); the model
  may declare any template instance's system (SPEC.md:147).
- Tests: browser, on the aws-sim copy: `sessions`' box at the top level draws three measure lines with sparklines and
  its state; unit: a `goal.NAME` in `show:` is a row of the parent's goal table, ancillary, and a bad one is a finding.

### As built (2026-12-01), where it differs from the plan above

- **Phase 1:** attention and the goal tables follow decision 4 (the system's own and what crosses in; no `or state =
  stuck`), so a goal stuck two levels down is in its own system's attention, not the middle one's.
- **Phase 2:** the goal tables stay goal-only (a row's link goes to a goal); each child is a row of a new *Inside*
  table under them (`$system | where kind = system | show name, goals inside, inside`), quiet when there is none. A
  `system` part reads `goals inside`, `stuck`, `state`, `inside` and `shows`. `costs` was left as it was (it already
  counts a system with everything inside it), and a `budget` is in every system above the blocks it covers. The Process
  view draws the view's materializations; a child's materializations **as one step** was not built (a child's materializations are
  not drawn at its parent's level at all). On the aws-sim copy the built-in `session` materialization is ergostat's own, in
  no system's view until a part uses it, so the top level's map no longer draws it.
- **Phase 3:** the measures come with the box in the graph answer (no request of the page's own) and grow the box; the
  Dynamics view no longer moves them to the panel only. The outline is heavy only for a goal inside that the view
  depends on (decision 4); every other goal's state is the box's quiet "inside" line, in the Blocks view too. **τ (how
  fast a closed block answers) was not built**: no reading of it exists to show yet without inventing one; it belongs
  with phase 4's inner-versus-outer check. `show: goal.NAME` draws that goal on the box and puts **no** row in the
  parent's goal table (decision 4); a goal outside the system is an error, `show-outside`. The model may declare any
  instance's system; its declaration takes the use's place whole (its `within:` too). `modelling` is one dashed box on
  the top-level Overview's Dynamics and Blocks (no `drop where internal` there), with no measures unless its `show:`.
- **`needs:` (the owner's yes of 2026-12-01):** on a system, a list of goals inside it at any depth (`goal.NAME`),
  declared, never inferred. Differences from the proposal: a needed goal is shown up there **only while stuck** (met,
  correcting or unmeasured, it is on its own system's pages only: met goals never percolate), where the proposal had it
  a row like any crossing whatever its state; a goal not inside is an **error** (`needs-outside`), not a finding, and
  one of the system's own is the finding (`needs-own`). The recursive rule: a goal reaches each ancestor that needs it,
  directly, and no other (`scope.py` 4: it is in exactly the systems that name it, ancillary, "shop needs goal x
  (payments)"; never in a system between, never carried up by being needed by one). While stuck it is a row of the
  system's goal table and attention, said "in payments" beside its name (a goal's and an attention row's `from`), in
  its stuck count, the box it is inside heavy (`fold.py`), and a row of its Blocks view; `check` says each system's
  needs in a line, `explain system.NAME` under *Needs*, a system row reads `needs`. **The top level's `needs:` (the
  proposal's second example) was not built**: the brief was a system's; the top level depends on a child's goal by a
  crossing, as before. The implicit dependence (an edge) is unchanged and shows its goal whatever its state.

### Phase 4: honesty and suggestions (two to three days; can wait)

- The residual on a box: an aggregate `show:` measure drifting from its parts, and an inner loop not clearly faster
  than its outer one (`numbers/residuals.py` reads only the flat model; the check is on the view).
- `explain system.NAME` suggests `show:` candidates, marked inferred.
- Tests: a fixture whose aggregate drifts shows the residual on its box and in `explain`; a cascade with τ inner = τ
  outer is noted, one with a tenfold gap is not.

## 5. Decisions for you

1. **Should `$system` change meaning to "what it contains, and a box a child" (phase 2), or should the start stay
   "every depth" and every default panel say `scope = $system`?** Recommended: change the start. It is what the docs
   already say, it makes the right thing the short thing, and every depth stays one phrase (`all | where in NAME`).
2. **Is the child's `show:` (overridable by the parent's author) enough, or do you want a separate pull written on the
   parent?** Recommended: `show:` alone. A system has one parent, so the two lists would draw the same box.
3. **Should `modelling` be a closed box on your top-level Overview diagrams** (its fit's state visible), instead of
   dropped by its `internal` flag, and may its `show:` put measures on it (SPEC today keeps upkeep's off)? Recommended:
   yes to the box, one dashed box drawn last, from phase 3; its measures only when the model writes its `show:`.
4. **Should modelling draft a chain `within:` the system its materialization is defined in**, rather than at the top level?
   Recommended: yes when the materialization is in a system; at the top level, as now, when it is not.
5. **Should a goal stuck below show as a row in every ancestor's goal table, or only on its box and in attention?**
   Recommended: as a row, marked with its system. The goal table is where you look first, and the algedonic rule is
   the price of hiding anything at all.
