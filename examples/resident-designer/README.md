# A designer: a resident agent that designs a goal's loop when the goal stays off

Two ideas joined ([docs/RESIDENTS.md](../../docs/RESIDENTS.md), *a designer*): a **resident** (a long-lived Claude
Code session bound to what it holds) and **designing a loop step by step** (the loop-design tools,
[docs/proposals/designing-loops-step-by-step.md](../../docs/proposals/designing-loops-step-by-step.md)). Built on
2026-12-04 as a prototype ahead of the owner's approval, at the owner's instruction; the owner decides.

The model is the review desk of `examples/loop-design`, running in real time: items arrive at 36 an hour (the flow
`arrivals`, a disturbance no valve controls), the desk (a proportional controller, 12 items an hour of reviewing for
each item over 10) asks the reviewers (`reviewer`, a program, the valve) to serve, and they serve at the rate asked
(`sim/world.py`, in the model's own units, so the design's test is this world as the model says it is). A
proportional desk alone leaves an offset: the queue starts at 14 and settles at 13, over its ceiling of 10 for good.
The goal `queue-short` has an **on-delay** of 20 s: off that long, ergostat records `goal.delayed`. That wakes the
**designer**:

```yaml
designer:
  type: ai
  agent: designer-ai                  # kind: ai, model: haiku: every step it makes is recorded with its rung, AI
  prompt: prompts/designer.md
  resident:
    items: {projection: ergostat.goal, states: [correcting, stuck]}   # bound to a goal while it is off
    sessions: {by: item, most: 2}     # a session of its own per goal: the same conversation when it goes off again
    turns-an-hour: 6
  on: {event: goal.delayed, emits: []}   # it wakes when a goal has stayed off past its on-delay; it prints no events
  drafts: [loop-design]               # the loop_design_* tools: new, next, step, expand, back, show, list, play
  tools: []                           # nothing else: no files, no shell, no valve on the world
```

The session starts a design from the model's own loop (`loop_design_new` with `reduce: true`, and `expand` until
nothing is left out), takes moves one at a time (`loop_design_next` lists them already tried on the test), stops at
the first step that is **better** on the test, and leaves the design on its page, its goal *done*. It asks nothing in
the Inbox: adopting is yours to do or not (`ergostat loop-design adopt`), never an answer to it. It cannot adopt:
`drafts:` serves no adopt, and a design changes nothing in the model or the world. `check` says so (*drafts-only*),
not *no visible effect*. The design keeps the model's own sensor (`run: python3 sim/world.py read, every: 2s`, drawn
as a program's reading) and its declared rates.

## Running it

```sh
cp -R /path/to/ergostat/examples/resident-designer /tmp/designer && cd /tmp/designer
free() { python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'; }
VM=$(free); WEB=$(free)
victoria-metrics -storageDataPath=/tmp/designer-vm -httpListenAddr=127.0.0.1:$VM &
export ERGOSTAT_HOME=/tmp/designer-home ERGOSTAT_METRICS_URL=http://127.0.0.1:$VM
```

**Without AI** (the scripted stand-in plays Claude Code: it starts `queue-short-1`, adds slow integral action,
`ti=2h`, judged better, and says so):

```sh
ERGOSTAT_CLAUDE="python3 /path/to/ergostat/tests/resident_fake_claude.py" FAKE_RULES=$PWD/sim/standin.json \
  CLAUDE_CONFIG_DIR=/tmp/designer-claude uv run --project /path/to/ergostat ergostat run --foreground --port $WEB
```

**Live** (haiku; one turn, about half a cent, measured below):

```sh
uv run --project /path/to/ergostat ergostat run --foreground --port $WEB
```

The queue is over 10 from the start; 20 s later the designer wakes, and its turn takes under a second with the
stand-in (about 15 s live). Then open:

- `http://127.0.0.1:$WEB/ergostat.loop-design`: the design it left; a row opens it: the loop as the textbook draws it,
  its scores beside the step before, every step *by designer-ai, AI*, each with its why;
- `http://127.0.0.1:$WEB/agents/designer`: the resident, its session per goal;
- `http://127.0.0.1:$WEB/goals/queue-short`: the goal, and under *Its loop designs* the design made for it;
- the run's line on the agent page says what it left (the design, the step, the missed share from and to); the Inbox
  has nothing to answer.

**To say hello**: open `http://127.0.0.1:$WEB/agents/designer` and type in the box under *Its conversation*
(`hello`), then Send (or ⌘↵): the answer shows under the box within a turn (about a second with the stand-in, a few
seconds live with haiku), *designer, AI agent, in session/designer-… answered: …*, and in the conversation above it.
Before the goal has woken it there is no session yet: your words open one (`designer-owner`); after its session ended,
it is taken up again. From a terminal: `ergostat message --about block.designer "hello"`.

**How long to wait.** Give it about half a minute with the stand-in, a minute live, before opening the pages above:
the goal must stay off past its on-delay (20 s) before the designer wakes. Once the goal is *done* its session holds
nothing, and ends after the default `idle:` of 30 minutes (the session list then says *idle*: not a fault).

`ergostat loop-design play queue-short-1204` (or `-1` with the stand-in) replays its steps in a terminal;
`ergostat loop-design adopt NAME --print` is what you would paste, if you like it. `sim/state/` keeps the world and
`loop-designs/` the designs: delete both (and the `ERGOSTAT_HOME` folder) to play again from the start; with
`loop-designs/` kept, the designer finds its design already there and goes on from it. Stop with Ctrl-C.

## The live run (2026-12-04, haiku, the world at the model's rates, the prompt as it is)

Run twice from a fresh copy, each in its own `ERGOSTAT_HOME` with its own VictoriaMetrics, Claude Code's
`CLAUDE_CONFIG_DIR` an empty folder holding only a copy of the login (`.credentials.json`), so nothing was written
under `~/.claude`. Both went the same way; the second, on the commit that holds only goals off past their on-delay:

The queue started at 14 and the goal went off at once; `goal.delayed` came 25 s later (*missed for 25s, past its
on-delay of 20s*). The designer's session took the goal and, in **one turn of 17 s, $0.0048** (the first run: 15 s,
$0.0052), made its design:

```
→ loop_design_new {"name": "queue-short-1204", "goal": "queue-short", "reduce": true}
  step 0: the model's loop: misses 100% of the test (the proportional desk's offset, 6 items over its ceiling)
→ loop_design_next     (every move tried on the test)
→ loop_design_step add-integral desk      mixed: missed 64%, but keeps swinging
  why: "the feedback moves tried so far do not beat it, and integral action is the feedback move that cuts the
        missed share most (to 64%), so I take it first before the arrivals feedforward, which needs a measurement."
→ loop_design_step add-feedforward arrivals    better: missed 1%; holds through the load; never leaves its band
```

It ended with its goal *done*: *Design queue-short-1204 step 2 is better than the model's loop: it misses 1% of the
test instead of 100%, and it settles within its band with no swings. [...] The design is on the loop-design page,
yours to adopt or not; I have not adopted it.* The Inbox: *nothing waits on you*; nothing refused; the model's file
unchanged; every step *by designer-ai (ai)*. The loop-design page, the goal's *Its loop designs* and the agent's *Its
runs* (woken by `goal.delayed`, the goal it held, $0.0048) drew it with no page error. All told, the two runs and a
login check cost **$0.0115**.

The first run found one fault, fixed since: the stock's residual was opened twice as a finding at the first look
(two `ergostat.finding.opened` a millisecond apart). On the earlier world (the run of round 3), the same prompt took
add-integral alone (85% to 22%, 13 s, $0.0045).

`tests/test_resident_designer.py`: `check`; the drafting tools served (and no other kind refused); the whole chain
with the stand-in, by the engine (goal.delayed → the session → step 0 from the model's loop, its sensor the model's →
add-integral, better → each step by designer-ai, rung ai → no question in the Inbox, no line refused → nothing
adopted, the model's file unchanged), in about 7 s.
