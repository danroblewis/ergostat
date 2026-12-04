# Designing a loop step by step: the review desk

A prototype, built ahead of approval at the owner's instruction of 2026-12-04
([the proposal](../../docs/proposals/designing-loops-step-by-step.md)). Nothing here changes the model or the world: a
loop design is a drawing with a simulator. It costs nothing: no AI is used.

The model (`ergostat.yaml`) is a review desk: items arrive (`arrivals`, about 4 an hour), wait in `queue`, and are
reviewed (`served`) by the reviewers, who are people. The goal `queue-short` keeps the queue at 10 or under. A second
loop keeps a `backlog` at 5 or under, through a limit (`lim`, at most 6 an hour) and a 15-minute wait (`dl`).

## Tonight, in a terminal

Copy the example into a fresh folder, start a VictoriaMetrics of its own on a free port, and point ergostat at a home
of its own (never your real `~/.ergostat`, never the VictoriaMetrics at 127.0.0.1:8428). From the repository's folder:

```sh
REPO=$PWD
ergostat() { uv run --project "$REPO" ergostat "$@"; }    # this checkout's ergostat (an installed one may be older)
LD=$(mktemp -d) && cp -R examples/loop-design "$LD/ex"
free() { python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'; }
VM_PORT=$(free) && WEB_PORT=$(free)
victoria-metrics -storageDataPath="$LD/vm" -httpListenAddr=127.0.0.1:$VM_PORT > "$LD/vm.log" 2>&1 &
export ERGOSTAT_HOME="$LD/home" ERGOSTAT_METRICS_URL=http://127.0.0.1:$VM_PORT
cd "$LD/ex"
```

Then design the queue's loop:

```sh
ergostat loop-design new tonight --goal queue-short     # step 0: the canonical loop (controller, valve, process, sensor)
ergostat loop-design next tonight                        # every move that applies, each already tried on the test
ergostat loop-design step tonight tune desk.gain=8       # one step: tried, judged against the step before, recorded
ergostat loop-design step tonight dead-time reviewer=15m # a truth of the world: the reviewers take 15 minutes to start
ergostat loop-design step tonight tune-simc              # SIMC's gain for that dead time
ergostat loop-design step tonight add-integral desk      # integral action: removes the offset P leaves
ergostat loop-design show tonight                        # the scores now and the step before, a sketch, every step
ergostat loop-design play tonight                        # every step so far, in words, each with a sketch of the queue
ergostat loop-design auto tonight --steps 3              # ergostat's program designer: makes a move only while one is better on every score
ergostat loop-design step tonight tune desk.gain=3       # (a step to go back from)
ergostat loop-design back tonight 1                      # step 1's loop, on the test as it is now, as a new step (nothing is deleted)
ergostat loop-design step tonight noise arrivals=20%     # a truth of the world: arrivals vary ±20%
ergostat loop-design adopt tonight --step 5 --print      # the best step's blocks to paste into the model (nothing is written)
```

What you will see after `step`: one line for the step, its verdict against the step before (*better*, *worse*,
*mixed*, *the same*, or *the test got harder* for a truth of the world), its scores in words, and the notes:

```
tonight: step 1: raised desk's gain from 2 to 8 (by the owner (person))
  better: missed 75% of the test (over its ceiling); ends a phase 1 item over its ceiling (inside its tolerance of 1, but the goal went off and stays off until back to 6); settles in 20m
  now: missed 75% of the test (over its ceiling); ends a phase 1 item over its ceiling (inside its tolerance of 1, ...); settles in 20m; never swings
  · reviewer (a person): the test assumes it does what it is told at once, at the rate it is told; ...
```

Read it as: a gain of 8 brings the queue down fast after the ceiling drops to 6, but it settles just under 7, inside
the tolerance and still over 6; once the goal has gone off it stays off until the queue is back to 6, so it misses
75% of the test.

The rest of the walk, as it scores today:

- **Step 2** (the reviewers' 15-minute wait): *the test got harder*. With the wait, a gain of 8 keeps swinging (11
  turns, to the end) and misses 30%.
- **Step 3** (`tune-simc`): SIMC's gain for a 15-minute wait is 1.714, lower than 8. *Mixed*: it never swings, but it
  is now too slow, and misses 85%.
- **Step 4** (integral action): *better*, missing 54%: the integral takes the offset away, but slowly (an integral
  time of 2h20m), so the queue is still over its ceiling for half the test.
- **Step 5** (`auto`): ergostat's designer adds a feedforward from arrivals (now measured): *better*, missing 0%. The
  feedforward cancels what arrivals do to the queue before it shows, and the feedback (P plus I) corrects the rest.
  `auto` then stops: no move is better on every score.
- **Step 6** (a gain of 3): *the same, as far as the test can tell*.
- **Step 7** (`back tonight 1`): step 1's loop on today's test, with the 15-minute wait: *worse*, swinging to the end.
- **Step 8** (noise on arrivals): *the test got harder*, missing 32%.

So the design to adopt is step 5, not the newest step (which is step 1's swinging loop under noise): `adopt tonight
--step 5 --print` prints step 5's blocks. `adopt` without `--step` prints the newest step.

Then reduce the backlog's own loop to its most primitive form, and put it back one part at a time:

```sh
ergostat loop-design new backlog --goal backlog-low --reduce   # step 0: pctl → clerk; the limit and the wait left out
ergostat loop-design next backlog                               # the first candidate: put back the next part
ergostat loop-design expand backlog                             # step 1: the limit back (at most 6 an hour): slower to settle
ergostat loop-design expand backlog                             # step 2: the 15-minute wait back: it keeps swinging
```

The second expand says *mixed: rebounds 23% of the step, but keeps swinging (6 turns, to the end)*: with a gain of 4,
a 15-minute wait in the loop is too long, and the backlog swings to the end of the test.

Each design is also a file you can read and edit: `loop-designs/tonight.loop-design.yaml` (ordinary model YAML under
`loop-design:`, plus `test:` and `reality:`). After editing it, `ergostat loop-design step tonight edit` records it.

## The page

```sh
ergostat run --foreground --port $WEB_PORT
```

- **Every loop design:** `http://127.0.0.1:$WEB_PORT/ergostat.loop-design`
- **One design:** `http://127.0.0.1:$WEB_PORT/item/ergostat.loop-design/tonight`

From top to bottom: the design's head (its goal, which step is shown, who made it, the verdict); **1 The loop** as a
block diagram; **2 How good it is**, each score in words beside the step before; **3 What it does on the test**: y and
the setpoint r, the error e and the command u over the test's 12 hours, the step before in a lighter line, the test's
moments marked (the ceiling lowered at 3h, arrivals doubled at 6h, back at 9h); **3b Every step**, the queue at
every step on one scale, oldest first, each step's move under its chart, the setpoint dashed and the moments marked; **4 What you could do next**, each
move already tried (its verdict, the share missed, the offset and the swings it would give), with a **Make** button
that records it as your step (the page shows the new step at once; for a reduced design the first row is *put back
the next part*); **5 The steps**, newest first, each with **Back** (that step's loop made the newest step); a click
on a step redraws the whole page as the design was then, the head saying *an earlier step* (a click on the newest
step comes back); **6 The design at this step**, its YAML; and, folded, its stocks and flows.

## Hands-on, on the page (round 3)

Build the loop yourself, a part at a time, and see each part's effect before you keep it:

- **Type a move** in the line above *4 What you could do next*, in the CLI's own words: `add-cascade`,
  `add-sensor arrivals mix=sum weight=0.5`, `remove dl`, `dead-time reviewer=15m`, `add-anti-windup`. Completion
  offers the move names, then the blocks, parts and keys (Tab takes the first). The move is tried at once: it is the
  table's first row (*MOVE (typed)*) with its verdict and **Make**, or refused with why; and the whole page is drawn as
  the design would be after it (a **preview**): *1 The loop* with the part in it, *2* its scores against now, *3* its
  run with now in the lighter ink, the head saying *a preview of MOVE on step N: not recorded until Make*, and the last
  pane of *3b*. **Make** records it as your step; Escape or **Clear** lets it go.
- **Click a block** in *1 The loop*: *4* narrows to its moves, its removal among them (`remove desk-i`; or refused,
  saying why: the valve, a cascade's inner controller), and *1b Its numbers* to its numbers, each in a small field.
  Change one (desk's gain 2 → 4) and the page is drawn as it would be, the same preview, until **Make**.

Second sensors mixed onto each other are drawn nested on the return path, one summer each (the first mixed nearest
the sensor), also inside an outer loop's inner frame; a design's diagram is scaled to the page's width.

```sh
ergostat loop-design new mixes --goal queue-short
ergostat loop-design step mixes add-integral desk
ergostat loop-design step mixes add-cascade
ergostat loop-design step mixes add-sensor arrivals mix=sum weight=0.5
ergostat loop-design step mixes add-sensor served mix=sum weight=-0.5     # a second mix onto the first: two summers
ergostat loop-design step mixes add-outer-loop wait 'hold=<= 8'           # both drawn inside queue-short's frame
```

**Anti-windup** (`add-anti-windup [INTEGRAL] mode=clamp|back`): while the queue is empty the reviewers cannot serve
more than arrives, whatever they are told, and a cascade's inner integral keeps raising what it asks. `clamp` holds it
(no step that would raise it while fewer than 1 is waiting); `back` moves it back toward what is served (back-calculation).
On the review desk it changes what the reviewers are *asked*, not the queue: with `add-integral desk relax=10h` and
`add-cascade` the queue runs empty from about 3h, and the inner loop asks 30 an hour without anti-windup, 11 with the
clamp. The queue is 0 either way, so the score *asks past empty* decides: while the queue is empty, what the command
asks beyond what the reviewers serve, summed over the test. The clamp is judged *better: the same on the test (missed
10%, was 10%), but it asks 29 items more than it can take while queue is empty (was 180 items)*, and `back` after it
*better* again (2.6 items, was 29). With the reviewers' 15-minute dead time and a faster inner loop (`tune
reviewer-loop.gain=1`) the clamp was judged *worse* (missed 27% → 28%) and `back` *mixed*: an honest result of the
prototype, kept. The stockroom's buyer orders from outside (no stock to run empty), so
`next` does not offer it there. Asked again with the other mode, it switches an integral's kind
(`add-anti-windup reviewer-loop mode=back` after the clamp); with no INTEGRAL named, `mode=back` takes the cascade's
inner integral, the only kind back-calculation fits, and a refusal says which integrals have which already.

The second worked example, where each added part plainly helps (primitive → PI → a cascade on the supply line → the
feedforward), is [the stockroom](../loop-design-stockroom/README.md).

## What the numbers mean

- **the test**: 12 hours, a controller pass every 5 minutes; the ceiling lowered from 10 to 6 at 3h (can it follow?),
  arrivals doubled at 6h (can it hold?) and back at 9h. Every step is tried on the same test, so steps compare.
- **missed**: the share of the test the goal is off, as the engine judges it (off once past 10 by more than its
  tolerance of 1, until back to 10 or under).
- **offset**: how far over the ceiling it settles, just before each change of the test, judged as missed is: while the
  goal is on, how far past ceiling + tolerance; once it is off, how far past the ceiling itself (an off goal stays off
  until back to the ceiling). A proportional controller alone leaves one under a steady load (it settles at
  r + d/Kp: 10 + 4/2 = 12 with a gain of 2); integral action removes it.
- **settles in**, **rebound**: after the ceiling is lowered, how long until within the band for good, and how far it
  comes back over. **peak**, **recovers in**: the same after the arrivals double.
- **swings**: turns bigger than the tolerance; *keeps swinging* when they last to the end (a gain too high for the dead
  time: Kθ past about π/2).
- **effort**: how much the command moves in all; the order's last word, never what makes a step worse.
- **epoch**: a truth of the world (`dead-time`, `most`, `ramp`, `sensor-lag`, `noise`, `does`) makes the test harder and starts
  a new epoch; steps are compared only within one.

**The valve is an assumption.** The reviewers are people: the engine only tells them a rate (as `ERGOSTAT_COMMAND`).
The test assumes they review at once, at the rate they are told. `reality:` makes that harder (they start 15 minutes
late; they do at most 9 an hour; they change pace slowly). The page, the CLI and every run's notes say so.

## A cascade, step by step: start primitive, add the integral, add a cascade, add a second sensor, compare

Each move is the textbook's, tried on the same test before it is recorded; the page redraws the block diagram as the
textbook draws it at each step, and **3b Every step** shows the queue at every step on one scale, each with the
setpoint dashed and the test's moments marked, the step's move under its chart, so scrolling down shows the behaviour
change as each part was added.

```sh
ergostat loop-design new walk --goal queue-short                          # step 0: r → Σ → Kp → reviewer → Σ ← d → 1/s → y
ergostat loop-design step walk add-integral desk                          # 1: Kᵢz/(z − 1) its own block under Kp, a summer adding them
ergostat loop-design step walk does reviewer=60%                          # 2: a truth: the reviewers do 60% of what they are told
ergostat loop-design step walk add-cascade                                # 3: an inner loop on the reviewers, nested in a dashed frame
ergostat loop-design step walk tune reviewer-loop.gain=0.25               # 4: the inner loop slower
ergostat loop-design step walk add-sensor arrivals mix=sum weight=0.5     # 5: a second sensor, mixed on the return path: queue + 0.5 h × arrivals
ergostat loop-design step walk add-filter tau=15m                         # 6: the measurement smoothed: 1/(τs + 1) in the sensor's box
ergostat loop-design back walk 5                                          # 7: step 5's loop again, as a new step (nothing deleted)
ergostat loop-design step walk add-feedforward                            # 8: K_ff from the measured arrivals into the inner setpoint
ergostat loop-design next walk                                            # among them: add-outer-loop wait hold="<= 1.3"
ergostat loop-design step walk add-outer-loop wait 'hold=<= 1.3'          # 9: an outer loop on the wait sets the queue's ceiling (a new epoch)
ergostat loop-design play walk                                            # every step, in words, with a sketch of the queue
ergostat loop-design adopt walk --step 8 --print                          # what to paste into the model: blocks, stocks, auxiliaries, parameters, changed goals
```

What it said, run on 2026-12-04 (the numbers are the prototype's own):

```
walk: step 1: added integral action to desk (desk-i): integral time 20m (0.5 a reading), within [0, 30]
  better: missed 22% of the test (over its ceiling); settles within its band; settles in 25m
walk: step 2: reality: reviewer does 60% of what it is told
  the test got harder: reality: reviewer does 60% of what it is told
walk: step 3: added a cascade: an inner loop holds served at the rate desk-sum sets (served-at, by reviewer-loop, 0.5 of the error a reading)
  mixed: missed 26% of the test (over its ceiling); settles in 25m, but peaks 2.5 items past its band; recovers in 6h
walk: step 4: weakened reviewer-loop's integral action ×0.5 (reviewer-loop: 0.5 → 0.25 ...)
  mixed: missed 23% of the test (over its ceiling); recovers in 3h10m, but ends a phase 2.4 items over its ceiling; rebounds 38% of the step
walk: step 5: added a second sensor on arrivals, mixed with queue by a summer: queue + 0.5 × arrivals (queue-mixed)
  better: missed 19% of the test (over its ceiling); settles within its band; settles at once
walk: step 6: filtered the measurement of queue-mixed: smoothed over 15m before the controller reads it (queue-mixed-seen)
  worse: missed 27% of the test (over its ceiling); peaks 0.8 items past its band; recovers in 2h35m
walk: step 7: back to step 5's loop (added a second sensor on arrivals, ...)
  better: missed 19% of the test (over its ceiling); peaks 0.47 items past its band; recovers in 50m
walk: step 8: added a feedforward from arrivals (measured): 1 × arrivals added to what desk-sum asks, the inner loop setpoint (arrivals-ff)
  better: missed 7% of the test (over its ceiling); holds through the load; never leaves its band
walk: step 9: added an outer loop: wait-held (wait <= 1.3) whose controller wait-ctl sets queue-short's setpoint
  another goal is judged: a new epoch, not compared
```

Read it as: integral action takes P's offset away (85% missed to 22%). The goal is a ceiling, so while the queue is
under it the error is 0 and an integral alone could only grow: the queue would drain to nothing and the valve stay at
what the worst moment needed, and no later load would show. Its leak (`leak:`, said in the step's notes) lets it relax
over about an hour while the goal is met, so the queue comes back up under the ceiling and the doubled arrivals at 6h
show in every later chart of **3b**. Then a truth: the reviewers do only 60% of what they are told (an uncertain valve
gain). The cascade's inner loop measures the rate actually served and holds it at what the desk asks, so the shortfall
is taken out inside the frame (it settles faster), but when the queue runs empty the reviewers cannot serve what the
inner loop asks and it winds up: it peaks after the load (*mixed*); a slower inner loop helps a little. The arrivals
summed into the measurement make the controller act before the queue grows (anticipation: 19%, settles at once). A
filter on that measurement only adds lag (worse), so `back` takes it out again, kept in the record. The feedforward
into the inner setpoint serves what arrives before the queue sees it (7%, holds through the load). The outer loop on
the wait (Little's law: the queue over what is served, an auxiliary the model has) moves the queue's ceiling; another
goal is then judged, so it starts a new epoch and is not compared (and **3b** at step 9 shows only the steps whose test
watches the wait; step 8, chosen in **5 The steps**, shows the queue's nine). Every move above leaves no `check` finding, and
`adopt --print` gives everything it added or changed (the auxiliaries, the parameter `arrivals-ahead: 0.5 h`, the goal
now holding `queue-mixed`, the sensor on arrivals), which compiles when pasted into the model.

The other structural moves: `add-feedforward [from=arrivals] [gain=1]` (the measured disturbance added to the command,
or to a cascade's inner setpoint: K_ff above the summer before the valve), `add-sensor PART mix=mean|max|min` (a rate
always weighted by a parameter in hours, so items are mixed with items; a second one mixes onto the first). On the page,
a click on a block of **1 The loop** narrows **4 What you could do next** to that part's moves (a click on the sensor:
the filter, a second sensor, its lag; on d: the feedforward, a second sensor, its noise; on the process: its lag, the
outer loop, the cascade); *Part reviewer ×* lets it go.

## An AI agent designing

The task, in `AGENT.md`: **keep the queue under 10 with this reviewer's 15-minute dead time.** `ai-design.sh` runs one
Claude session (`claude -p`, haiku by default, a budget of $0.50) that may use only the MCP tools `loop_design_*`
(`ergostat mcp`), passing `by: designer`: the model declares `designer` as an AI agent, so each step is recorded as
*designer (AI)*, with its rung, and `play` replays them. Its whole transcript is kept in `ai-design.jsonl`.

```sh
sh ai-design.sh                      # (ERGOSTAT=/path/to/ergostat when it is not on the PATH)
ergostat loop-design play ai-desk    # its steps, by designer (ai), each with its why
```

The run of 2026-12-04, late afternoon, after round 3's fixes (haiku; 15 turns, 30 s; **$0.02**), its tool calls and
words:

```
→ loop_design_list {}
→ loop_design_new {"name": "ai-desk", "goal": "queue-short", "by": "designer"}
→ loop_design_step {"move": "dead-time", "args": ["reviewer=15m"], "why": "Put the truth in first: reviewers take 15
    minutes to start on what they are told. Later steps are compared only with steps in this epoch."}
→ loop_design_next {"name": "ai-desk"}
AI: The feedback options are not yet good enough, so I'll take the best feedback move: integral action on the desk.
→ loop_design_step {"move": "add-integral", "args": ["desk"], "why": "... cuts the missed share from 85% to 54%.
    Feedback first; feedforward saved for last."}
→ loop_design_next {"name": "ai-desk"}
AI: Integral action is in and the missed share is down to 54%. The best remaining feedback move is the cascade (39%
    missed), so I'll take that next.
→ loop_design_step {"move": "add-cascade", "why": "Lowest missed share among feedback moves (39% vs 54%) ... It still
    swings and rebounds, so the next step should address that."}
→ loop_design_next {"name": "ai-desk"}
AI: Only one feedback move is rated "better" now: a summer that mixes a second sensor on arrivals with the queue. It
    leaves the missed share unchanged (39%) but cuts the peak from 4.2 to 1.1 items past the band and recovers in 55m.
→ loop_design_step {"move": "add-sensor", "args": ["arrivals", "mix=sum", "weight=0.5"], "why": "..."}
→ loop_design_next {"name": "ai-desk", "part": "arrivals-ff"}
→ loop_design_next {"name": "ai-desk"}
AI: The feedforward is the last step the brief asks for, and it is rated better: missed share falls from 39% to 3%.
→ loop_design_step {"move": "add-feedforward", "args": ["from=arrivals"], "why": "..."}
→ loop_design_play {"name": "ai-desk"}
AI: I built `ai-desk` for queue-short: integral action on the desk, a cascade holding the reviewers' rate, and a summer
    mixing a second arrivals sensor with the queue, with the feedforward from arrivals added last. ... Feedback alone
    left 39% of the test over the ceiling and the loop swung six times before settling, and the feedforward cut that to
    3% and settled at once. The feedforward and the summer both need arrivals measured, which the real desk may not
    have, so without that measurement the design falls back to the 39% feedback-only result. Nothing is adopted; that
    is the owner's decision.
```

The design it left (`loop-design play ai-desk`, each step *by designer (ai)*):

| step | move | verdict | missed |
|---|---|---|---|
| 0 | the canonical loop (P, the reviewers, the queue, a sensor) | | 85% |
| 1 | reality: the reviewers take 15m to start | the test got harder | 85% |
| 2 | add-integral desk (integral time 2h20m) | better | 54% |
| 3 | add-cascade (an inner loop on the reviewers' rate) | mixed (keeps swinging) | 39% |
| 4 | add-sensor arrivals mix=sum weight=0.5 | better (peaks 1.1 items past its band) | 39% |
| 5 | add-feedforward from arrivals (into the inner setpoint) | better | 3% |

**The same with no AI**: ergostat's program designer makes only a move judged better on every score, best first,
recorded *by ergostat loop-design auto (program)*:

```sh
ergostat loop-design new auto-desk --goal queue-short
ergostat loop-design step auto-desk dead-time reviewer=15m
ergostat loop-design auto auto-desk --steps 5
```

It takes the feedforward at once (missed 85% → 0%, better on every score) and then stops: *no move is better than now
on every score*. The AI, told to design the feedback first, took the longer way and said why at each step.
