# The Supervisor: a resident agent that designs the model with the owner

Status: **proposal** (2026-12-04), for the owner to read; a **prototype is built** and was run live with real Claude:
[examples/supervisor-sre](../../examples/supervisor-sre/) (its README has the run: four asks, $1.29). §12 says what
of this is built. Builds on
[resident-agents.md](resident-agents.md) (SPEC §9.3, *A resident*) and the change path of SPEC §12b and §12e.

## The need

The owner, in their words: *"If there was some way to help me build those feedback loops, like some agent help, or
some integration agent that I could talk to and ask for changes or new feedback loops, that might help me a lot. Using
an AI agent as an integrator for high-frequency events would be expensive, but if I could ask a daemon-type
long-running agent, who lives in a control loop, to modify the system for me, and it has access to the current model
and data and items, it might be very useful."*

The setting: an SRE's work (chat, tickets, pages) collected into ergostat; loops such as "which team is in an outage,
near a release, or needs SRE help". The pain was hours of YAML and dashboards. NOTES.md already names the role: the
**Supervisor**, "the agent that helps maintain ergostat, build it out, and improve the setup", and invariant 3: "Adding
a role is designing the system, done by the owner or by the Supervisor on their behalf."

## The idea in one paragraph

The Supervisor is a **resident `ai` block** whose work is the model itself. The owner talks to it in chat; it reads the
model, the record and the items; it answers questions from them; and it changes the model **only by proposing changes
on the path every change already takes** (checked, dry-run on the whole model, judged, written by the `accept:`
policy, undoable). It never edits a file and never acts on the world. It is woken only by what it is asked and by a
few signals it is told to watch, and it is held by a daily budget. Each change says why, its evidence, what the dry
run said, and what it will measure to know the change works.

It is not a new kind of thing. It is a role (designing the model) filled by an agent (a resident Claude Code session,
rung AI), with sensors (its read tools), a controller (the session), and valves (the proposal line, the Inbox ask).

## 1. The YAML

```yaml
agents:
  supervisor-ai: {kind: ai, model: sonnet, description: "the Supervisor: one resident session that designs the model"}

blocks:
  supervisor:
    type: ai
    agent: supervisor-ai
    function: design
    description: designs and changes the model with the owner, through proposals only
    prompt: prompts/supervisor.md        # (later: a library prompt, `use: supervisor`; see Open questions)
    resident:
      handoff: 120000
      gap: 20s
      turns-an-hour: 12
    sees: [query, explain, check, findings, status, items, events, why, try_change]   # read tools (new: §3)
    on: {event: [loop.off], emits: []}   # optional: the signals it watches (§4)
    actions: []                          # no valve on the world
    tools: []                            # no file, no shell: it reads through `sees:` and writes through proposals
  judge: {type: judge, every: 30s, accept: all}   # its changes judged and written by policy; `owner` (the default):
#                                                   each waits in the Inbox
budget: {daily: 3, max-cost: 0.5}
```

**Decision: a resident `ai` block, not a built-in.** Invariant 12: ergostat adds nothing of its own accord. A model has
a Supervisor only when the owner writes one (or a template use adds it). Everything a resident has (the session, the
batch, the handoff, the budget, the breaker, the run guard, the AI hold, its object and page) applies unchanged.

## 2. Inputs: what wakes it

| Input | How it arrives | Cost when idle |
|---|---|---|
| The owner's chat | `ergostat message --about block.supervisor "..."`, the page's `POST /api/message`, the agent page's Transcript with `send:` (the coming side sheet) | none |
| Questions from other agents | a block's `{"message": ..., "about": "block.supervisor"}` line (needs: a block may address a message to another block; today only the owner's words are routed; Open question 4) | none |
| Signals it is told to watch | its `on:` (`loop.off` of chosen goals, a fault, a finding raised) and `every:` (a slow heartbeat), batched while it is busy, as any resident's | none until one fires |
| The Inbox's answers to its asks | the resident's `answer` wake | none |

**Decision: low rate by construction.** The Supervisor is not an integrator of high-frequency events (the owner's own
point). It never reads the event stream as it flows; it reads the **state** (the model query, items, goals) when woken.
Its `on:` names rare events only (a goal going off, a change of its own written or turned down), `gap:` batches what
arrives together, `turns-an-hour:` caps it, and a wake with nothing new is no turn and costs nothing (§9.3).

## 3. What it can see: `sees:`, read tools on the session's own MCP server

A gated session today gets only `mcp__actions__*` (its valves) and the built-in tools in `tools:`. A shell running
`ergostat ...` is the wrong door: Claude Code's OS sandbox has no network and writes only in the folder, so the CLI
cannot reach the running engine's state reliably, and Bash is a door to everything else.

**Decision: `sees:` on an `ai` block** lists read tools that ergostat's own MCP server (the one that serves its valves,
`ergostat.actions.server`) serves beside them, as `mcp__actions__NAME`. They run in ergostat's process, outside the
session's sandbox, and read only. They are **sensors, never valves** (invariant 2): none of them records an event that
changes an item, the model or the world. `sees: all` gives every one.

| Tool | What it answers | Built on |
|---|---|---|
| `query` | any model query, SQL, PromQL or events-language query, as the Query page asks it (bounded rows and time) | `query.drafter.run_query` |
| `explain` | the model or one part in sentences | MCP `explain` |
| `check`, `findings`, `status`, `measures`, `coherence` | the model's errors and findings; every goal now; its quality | MCP |
| `items`, `why`, `held_up` | a materialization's items; why one is not done | MCP |
| `events`, `events_query`, `events_shape`, `events_kinds` | the record, and its shape, to write materializations from | MCP |
| `materialization_try`, `materialization_review`, `try_change` | a draft tried on a scratch copy, recording nothing | MCP |
| `templates`, `where_drawn`, `spec` | what the model can be built from | MCP |

"Why does it think X" is the model query's `lineage` (each field's **set in**: the run or event that last set it) and a
run's trace (`all | item ergostat.run/B/R | items | field woke`, `field did.conditions`): both through `query`.

Left out on purpose (they write): `answer`, `message`, `record_event`, `read_sensor`, `report_done`, `add_use`,
`scaffold`, `report_upstream`, `library_update`.

## 4. What it can do: only through valves

| Valve | How | Who decides |
|---|---|---|
| **Propose a model change** | a `{"propose": {...}}` line in its turn (any block may print one: SPEC §12b *A proposal*), carried by the wrapper as any line | the existing path, below |
| **Ask the owner** | an `{"ask": ...}` line: an Inbox entry (kind `resident`), answered yes or no with a note | the owner; `accept: all` never answers it |
| **Answer the owner** | an `{"answer": ...}` line on the message | (words, not an act) |
| **Draft a page** | a proposal of kind `display` (`dashboards:` alone, existing panel kinds only); or, where the modelling template has `pages: ask`, a question to the page drafter (`ergostat.question`) | `display: auto` or `accept: all` writes it; else the Inbox |

Never: an edit to a file (it has no file tool), a command, an action on the world. A notify valve it designs into the
model is the **model's** valve, run by the model's own blocks under their gates, never by the Supervisor.

### The change path, unchanged, plus one kind of evidence

1. **Made**: the proposal line, recorded as made by `supervisor` (rung AI), caused by its turn's run.
2. **Checked** (`improve.submit`): its evidence verified; its edit applied to a scratch copy, compiled, `check`ed,
   replayed where it moves dynamics; **the whole-model dry run** (nothing that would not compile or check, no dependent
   left unresolved); refused at once otherwise, and the refusal is the turn's to read next time.
3. **Judged** by the judge: what a replay can judge (a value, an equation, stocks and flows) on the record after it; a
   change of words by `check`; **a change the owner asked for** (below) by `check` and the dry run: passed when it
   makes no new finding.
4. **Written** by the `accept:` policy: `accept: all` writes what passed (the owner's 2026-11-30 "I don't want to
   approve anything"); short of it, it waits in the Inbox with its reasons and diff; the write runs the dry run again
   and reads the model back (`modelwrite`).
5. **Undone** by Revert (any change) and, under the modelling templates' change pipeline, reverted by policy when its
   verification regresses (§12e3).

**New evidence: `asked:ergostat.message/ID`.** Today a proposal must cite evidence ergostat can check that bears on
the change (a finding, a fit statistic, a residual, a request...). A new loop the owner asked for has none of those:
its reason is that the owner asked. **Decision:** the owner's message is evidence. `asked:ergostat.message/ID` is
checked (the message exists, is the owner's, and was routed to this block) and supports any change its block makes
(the owner asked that block). A change citing it is **asked**: the judge passes it on `check` and the dry run (no new
finding), as a change of words is passed, because the record cannot yet say anything about a loop that does not exist.
Everything else on the path is unchanged.

**Decision: no new judge for designs.** A designed loop cannot be replayed before it exists. What makes it safe is
what makes any change safe here: the dry run (it compiles, checks and resolves), the policy (who writes it), Revert,
and the measurement it names (below), checked by the Supervisor's next turns and visible to the owner.

## 5. How each change is explained

Each proposal carries, on its `ergostat.model-change` item (its page, the Inbox entry, `ergostat proposals --show`):

- **why**: `reasons[].says`, in the owner's words where it can ("you asked for a loop that tells you when a team seems
  to be in an outage");
- **evidence**: `asked:` the message, and whatever else bears (a `query` it ran, as a reason whose evidence is the
  owner's message; a finding it answers);
- **the dry run's result**: what `check` said of the model it leaves (findings answered and made), recorded by
  `improve.submit` already;
- **what it will measure to verify it**: a new key, `verify:` (text, and optionally a model query and what its answer
  should be: "after 30 minutes, `team-outage` has items for the teams whose incident threads say so, and goal
  `no-team-in-outage` went off when payments' incident began"). Kept on the change; the Supervisor is woken when its
  change is written (`on: {event: ergostat.model-change.accepted}`, filtered to its own) and reports against it later.

And it says all of it in chat, in plain words, before the change lands.

## 6. Cost

- Woken only by asks and watched signals; idle costs nothing (§9.3).
- `budget: {daily: N, max-cost: M}` (the model's AI day, shared with the model's other AI blocks; Open question 3) and
  `turns-an-hour:`.
- Each turn is a run with its cost; the Supervisor's object folds `cost_usd` and `turns`. A turn reads the **state**
  through bounded tools, never the record whole.
- A handoff (`handoff:`) keeps the context, and so each turn's cost, bounded.

## 7. The ladder

Invariant 5: the Supervisor starts at the top rung and the work moves down. Each design it makes is recorded: the
owner's words, the change, its verdict, what it measured. Repeated designs show what could become:

- a **template** (a `uses:` instance): "a loop that tells me when a team is in X, with the threads that show it" asked
  three times for X = outage, release, help is one template with a parameter;
- a **rule** (a materialization's `when:`) the owner keeps tuning by words, which the Supervisor stops being asked about;
- **nothing**: a question it answers the same way every time becomes a dashboard, and stops being asked.

**Decision: it says so.** When a design repeats one it made (by its parts' shape), its proposal says "this is the third
loop of this shape; a template would make the next one without me", and it may draft that template as a proposal of
its own (a library file is not the model's: Open question 5).

## 8. Safety

- **Never by itself on what the owner declared**, short of `accept: all`: a change that removes or rewires a part the
  owner declared (no `inferred:`) waits in the Inbox (the judge's `owners`). Under `accept: all` the owner chose to be
  asked nothing (2026-11-30), and the Supervisor's changes are written as any other's are under it.
- **Everything it adds says so**: `inferred: ergostat.model-change/ID` on each part (invariant 11), so a part it added
  is never mistaken for the owner's; the owner takes the key away to make it theirs.
- **Undoable**: every write is an `ergostat.model-change` with Revert; the dry run guards the undoing too.
- **No change to who decides**: a proposal that changes the judge's `accept:`, a block's `accept`, or its own block is
  refused (`improve.governs`), whoever made it. The Supervisor cannot grant itself anything.
- **No valve on the world**: its `actions:` is empty; a notify valve it designs is the model's, under its own gate
  (and `accept: all` never answers an action on the world).
- **Held like any agent** (invariant 6): measured (each turn a run, its claims checked), bounded (budget, breaker,
  turns an hour, the AI hold), acting only through its valves.

## 9. What it will not do

- **Act on the world.** It designs the valve; the model's own block opens it.
- **Edit files, or run commands.** Its only write is the proposal line.
- **Read the stream as it flows.** That is the collectors' and materializations' work; the Supervisor designs them.
- **Infer structure on its own initiative.** That is modelling's (modelling2/3: the record's materializations, stocks,
  flows and loops, inferred and judged against persistence). The Supervisor builds **what the owner asks for**; it may
  read what modelling found (`findings`, `ergostat.structure`) and cite it.
- **Answer the Inbox for the owner**, or approve its own changes.
- **Add a component or a panel kind.** A page it drafts uses the existing panel kinds and model queries (the Design
  Bible); a page that needs a new kind is an ask, not a draft.
- **Change who decides** (above).

## 10. Relation to what exists

- **The modelling templates** infer structure from the record (materializations from unexplained events, stocks and flows,
  observed loops) and propose it on the same path. The Supervisor builds what the owner asks for, in the owner's words.
  They meet on the path: both are proposals, judged and written alike; they are told apart by `made_by` and its rung.
  Neither is needed for the other.
- **The integrator** (examples/resident-integrator) is a resident on the **work**: its items are changes to merge, its
  valves act on a repository. The Supervisor is a resident on the **model**: its "items" are the owner's requests and its
  own changes, its valves are the proposal line and the Inbox.
- **`ergostat chat`** (ergostat/supervisor.py) is the Supervisor of the TOML era: a Claude Code session in the
  repository that edits files directly. It predates proposals, the judge and the dry run. **Recommendation:** retire it
  once this lands, and make `ergostat chat` open a chat with the model's `supervisor` block when it has one.
- **The page drafter** answers a question with a page (`pages: ask`). The Supervisor may ask it; where the model has
  none, it drafts a `display` change itself.

## 11. Open questions, each with a recommendation

1. **Should a Supervisor's change to declared structure ever be written under `accept: all`?** Recommendation: yes,
   as every change is under `all` (the owner's rule); but its chat says so before, and Revert is one click.
2. **Where does `verify:` get checked: by the Supervisor, or by ergostat?** Recommendation: by the Supervisor's next
   turns for now (it is told its change was written; it runs its query and says what it found). Later, ergostat runs a
   `verify:` query itself at the time named and records verified or not, as §12f verifies the improver's changes,
   with no AI spend.
3. **Its own budget, or the model's?** Recommendation: the model's `budget:` (one day's spend for all AI), and a
   `turns-an-hour:` low enough (12) that it cannot eat the day alone. A per-block budget is a separate, general change.
4. **Questions from other agents.** Today only the owner's words are routed to a block. Recommendation: let a block
   print `{"message": TEXT, "about": "block.supervisor"}`, routed as the owner's are but marked with its sender and
   rung, and never `asked:` evidence (only the owner's words are).
5. **Templates it drafts.** A library template is not the model's file, so the change path cannot write it.
   Recommendation: it proposes the template as a `uses:` instance of a local template folder inside the model, which
   is the model's; promoting it to a library stays the owner's.
6. **One Supervisor per model, or per system?** Recommendation: one per model; a system's page opens the same chat,
   with the system as context (the message's `about`).
7. **Which model?** Recommendation: sonnet by default (designs need judgement and YAML that compiles); the prototype's
   README records what a live run cost.

8. **Should `asked:` need a request for a change?** In the live run, asked only "why does it think search is in an
   outage?", it proposed the fix in the same turn, citing that message, and the fix was written. Recommendation: keep
   it (the owner's "don't idle on questions"), but say it in the answer first ("I am changing the rule so that ..."),
   as it did; revisit if a fix lands that the owner did not want.
9. **Tell it what became of its changes.** Its next turn is not told; it reads `changes` itself. Recommendation: the
   resident's batch carries its own changes' verdicts since its last turn, as it carries the Inbox's answers.
10. **A `when:` edited is classed `parameter`** (`improve.kind_of` reads an expression as a value). The asked path
    judged it right regardless; the label should say structure (a materialization's rule).
11. **The `spec` tool is the whole SPEC** (1.25 M characters, refused for its size in the run). Recommendation: a
    section by name.

## 12. What is built, and what would be next

Built (2026-12-04; `ergostat/actions/sees.py`, `actions/server.py`, `actions/prepare.py`, `actions/sandbox.py`,
`numbers/improve.py`, `numbers/judge.py`; tests/test_supervisor.py):

1. `sees:` on `ai` blocks: compiled, written into the session's sandbox, served by `ergostat.actions.server` (read
   only; reuses `mcp.Server.call` and `query.drafter.run_query`; plus `model_file` and `changes`; the project read
   again when the model's files change).
2. `asked:ergostat.message/ID` evidence in `improve` (the owner's, sent to the proposing block); the judge passes an
   asked change on `check` and the dry run, reporting the findings it makes; `try_change` checks as the block would.
3. `verify:` kept on a change.
4. A materialization a block adds is stamped `# inferred:` (invariant 11), as modelling's are.
5. The example's prompt and the example.

Next: block-to-block messages (Q4); the batch carrying its changes' verdicts (Q9); `ergostat chat` reopened on the
resident; ergostat checking `verify:` (Q2); a library prompt (`use: supervisor`), so a model adds a Supervisor in one
line.
