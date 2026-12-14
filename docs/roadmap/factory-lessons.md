# What the factory learned, and whether every user has it

Status: research note, 2026-11-29. No code is changed by it.

Applied since, at the owner's ask (2026-11-29): lessons 4 (an hour's timeout), 6 (the usage limit a hold), 8 and 9
(refused tool calls counted, and the session told what to do), 12 (kept session copies pruned; 11 was done by
8f11521ca), 16 and 17 (`ai-unbounded`, and a spend goal fails closed); §3.14 (the page rule in the factory's
knowledge), §3.17 (the guide's line on the modeller and `budget:`) and §3.19 (the `per:` what-if crash).
AGENT-GUIDE §3b, *What every `ai` block gets without asking*, says them.

The owner asked: "I wonder if there were other learnings we still haven't applied from our ergostat-on-ergostat
experiment." This note answers that question. It is built from everything the factory wrote down:

- the factory's model: `ergostat.yaml`, `dev/model/*.yaml`, `dev/prompts/*`, `dev/bin/*` and `dev/README.md`;
- its knowledge: `dev/knowledge/{decisions,house-rules,review-lessons}.md`;
- its 430 records in `dev/records/`;
- the overnight plans and reports, `docs/roadmap/overnight-2026-11-19.md` and `docs/roadmap/overnight/*.md`, with
  `factory.md` among them;
- `docs/proposals/harness-as-control-system.md`.

Each lesson was checked against the product as it is on main (b311aa44b): the engine (`ergostat/`), the library
templates (`ergostat/library/templates/`), what a block gets when it sets nothing, the React page
(`ergostat/web/ui/src`), `docs/AGENT-GUIDE.md` and `docs/MODELLING-WELL.md`.

A lesson's **status** is one of three:

- **default**: already in ergostat for every user. Where it is opt-in (a `use:` template, a `budget:` key), it counts
  as default when the guide tells a modeller to use it. Invariant 12 forbids switching it on for them.
- **factory-only**: specific to developing ergostat (git, the suites, the merge queue, reviews of diffs).
- **should be default**: worth having for everyone, and not there yet. Each comes with a proposed change in one line
  and a size: **S** is a doc line, a check finding or a few lines of code; **M** is a feature of a day or so; **L** is a
  template or a subsystem.

One finding frames most of the rest. A plain `type: ai` block with no `run:` gets very little of what the factory
relies on. The engine runs a bare `claude -p` (`AI_COMMAND`, `ergostat/spec/engine.py:71`), with:

- the generic block timeout of 300 s (`spec/compile.py:2215`);
- no session item, so no transcript (the built-in `session` kind of `spec/ir.py`, commit 6392bc5da, is made only by
  `ergostat session`);
- no renewal of its lease from transcript activity (`leases/dispatch.py` reads `claude.*` events);
- no measure of the tool calls it was refused;
- no recognition that the provider's usage limit is a pause.

The factory had all of these, because its ai blocks run `dev/bin/sessions.py` and `fac.py`. Most of the valuable
should-be-defaults below are that gap, item by item.

## 1. Every lesson

Sources: `R/` is `dev/records/`, `O/` is `docs/roadmap/overnight/`, `K/` is `dev/knowledge/`, `M/` is `dev/model/`.

### AI sessions and their cost

| # | Lesson | Source (quote) | Status | Where it is, or the proposed change (size) |
|---|---|---|---|---|
| 1 | An AI session is an item, its transcript folded as `claude.*` events and shown as the conversation | `ergostat.yaml` session kind ("transcript: claude-session # Claude Code's own session file, the token scrubbed: shown as the conversation") | should be default | The built-in `session` kind exists (`spec/ir.py`, 6392bc5da), but only `$ERGOSTAT_CMD session` creates one. Make a plain `ai` block run through `ergostat session BLOCK` by default (M) |
| 2 | A session's transcript is shown as a conversation on its page | `ergostat.yaml` (as above); built in 629c72e2c, "Files on items shown as what they are" | should be default | Lost in the React port. No `claude-session`, `tool_use` or conversation view in `web/ui/src`, only the old `.convo` CSS. Add a conversation panel kind for a session's `messages`/`tool_calls` fields (M) |
| 3 | A session is related to the item it worked on, so the item's page lists its sessions | `ergostat.yaml` session relations ("gap: gap # the gap it worked on: the gap's page lists its sessions") | should be default | `session.started` (`ergostat/session.py`) records run and block, not `$ERGOSTAT_ITEM`. Add an `item` relation (S) |
| 4 | An AI run needs a long timeout; five minutes kills a real session | `M/building.yaml:303` ("lease: {ttl: 90m, attempts: 2} / timeout: 6h") | should be default | The block timeout is 300 s for every type, though `LEASE_TTL` already varies by rung (ai 40 m, `spec/ir.py:973`). Default `timeout:` by rung, ai 1 h (S) |
| 5 | A silent session's lease is renewed while it works | `dev/bin/fac.py` ("an AI session that prints nothing for an hour") | default, for `ergostat session` only | `leases/dispatch.py` renews from `claude.*` activity. Plain blocks get it once 1 is done |
| 6 | The provider's usage limit is a pause until its reset, not a failure: no attempt spent, no dead letter | `R/an-ai-usage-limit-stop-pauses.md` ("a provider usage-limit stop is a pause, not a failure"); `dev/bin/aihold.py`; `M/budget.yaml` goal `ai-not-held` | should be default | Nothing in `ergostat/` recognises it. Worse, the answer comes back as `subtype: success` ("claude: success: You've hit your weekly limit · resets Nov 24", R/dashboard-declaration-and-api.md), so `session.py` counts the run as done. Detect it, hold every `ai` takes block until the reset as a built-in fault, give the lease back uncounted, and say so in the status (M) |
| 7 | An unreachable AI service is an outage: the item goes back uncounted | `dev/README.md` ("A run that fails because Docker or the AI service cannot be reached gives its item back uncounted") | should be default | `takes: {faults: {healthy:}}` exists (`leases/faults.py`, AGENT-GUIDE:129), but only with a sensor the user declares. Classify a session's connection errors as an uncounted nack (M) |
| 8 | Tool calls an AI session is refused are counted, with a goal of none | `M/measures.yaml` ("no AI session is refused a tool call (a missing permission shows the first time)"); `O/implementors-can-clean-up.md` ("at least 9 gaps parked with their work done") | should be default | The engine ignores Claude's `permission_denials` ("denials" appears nowhere in `ergostat/`). Record them on `session.ran` and `agent.ran`, add `ergostat.ai.denials`, and put the goal in AGENT-GUIDE §3b (S) |
| 9 | A headless session is told: nobody answers, so take the reversible option and say so; name a refused command, never work round it; say where you stopped | `dev/prompts/implementor.md` ("Nobody will answer questions: take the most reversible option and say so ... If a command is refused, say which one") | should be default | `AI_FOOTER` (`engine.py:72`) has only the output protocol. Add those three lines (S) |
| 10 | A session's brief names the shell rules its allowlist really permits | `R/sessions-know-the-shell-rule.md` ("reviewer.md told the reviewer to run ... which its allowlist refuses") | should be default | Generate the tools part of an ai block's brief from the tools it is granted (M) |
| 11 | Kept transcripts are scrubbed of secrets and capped in size | `dev/bin/sessions.py` ("CAP = 20 * 1024 * 1024 ... the session token scrubbed from each (and asserted gone)") | should be default | `ergostat/session.py:154` copies the transcript whole (`shutil.copyfile`). Scrub secret env values, cap at 20 MB and note the cut (S) |
| 12 | Kept transcripts are removed after a while | `M/resources.yaml` ("removes session folders past [resources] session_keep_hours"); `dev/bin/cleanup.py` | should be default | `<state>/sessions/` is never pruned, a cost that grows with the record. Put it under `storage:` retention and count its size in `use: upkeep` (S) |
| 13 | Each AI run reserves from a day's budget before it starts, and fails closed | `O/run-budget-reserve.md` ("a day's AI budget that every block run of a YAML model reserves from before it starts") | default | `budget: {daily, max-cost}`, `ergostat/costs/budget.py`, AGENT-GUIDE §3b |
| 14 | A run of unknown cost is charged its whole reserve, never $0 | `O/ai-call-failures-are-failures.md` ("during a 429 outage each run recorded $0, used up a try"); `K/review-lessons.md` §3 | default | `costs/budget.py`, `numbers/modeller.py`, `session.py` `remaining` |
| 15 | A run is killed when its reported cost reaches its reserve (T1) | `R/t1-a-run-stopped-at-its-spend.md` | default | `ERGOSTAT_MAX_COST`, `costs/budget.py`, `engine.py` |
| 16 | Every AI block is bounded by money; a model with AI and no cap is a finding | `M/budget.yaml` ("Both fail closed: a spend not read ... stops the sessions") | should be default | `budget:` is opt-in, and with none `budget.ask` returns "no budget applies" (`costs/budget.py:177`) and runs go uncapped with no word from `check`. Add a check finding `ai-unbounded` for an ai block with no `budget:` and no gate on a cost goal (S) |
| 17 | A spend that cannot be read counts as over: the gates close | `M/budget.yaml` ("on-stale: \"off\" # a spend not read is counted as over: the gates close") | should be default | AGENT-GUIDE §3b's `ai-budget` goal has no `on-stale`, so it acts on a stale reading. Add `on-stale: "off"` to the example, or default it for goals on `ergostat.cost.*` (S) |
| 18 | Each role has its own per-session cap | `dev/README.md` ("each costs at most its `*_session_usd`") | should be default | `reserve_of` (`costs/budget.py`) is one `max-cost` for every block. Allow `max-cost:` per block or agent (S) |
| 19 | The daily cap is written in one place, and the programs read it from there | `M/budget.yaml` ("THE DAILY CAP IS HERE, AND ONLY HERE") | should be default | A user writes `budget.daily` and the goal's `hold` separately. Let a goal's hold name `budget.daily` (S) |
| 20 | ergostat's own AI calls (the modeller, the judge, the redesigner) count against the same budget | `O/run-budget-reserve.md` ("GAPS.md gets an entry for bringing the in-ergostat AI calls under the budget"); `R/ergostat-s-own-ai-calls-under.md` | default, with a doc contradiction | `runner.py`, `costs/budget.py`, `numbers/modeller.py`. AGENT-GUIDE says at line 636 that the modeller's calls are outside `budget:`, and at 657 that they reserve. Fix the guide (S) |
| 21 | AI inside ergostat runs on the cheapest model by default | `K/house-rules.md` ("AI inside ergostat runs on haiku by default, with its cost recorded") | should be default | The modelling template is on haiku, but `ergostat session` defaults to `sonnet` (`session.py:426`, since 374b9c6a0). Pick one and say it in the guide (S) |
| 22 | The modelling tier's AI is off until asked, so a fresh model costs nothing | `library/templates/modelling/template.yaml` ("off by default, so a fresh model costs nothing") | default | the template's `ai:` |
| 23 | A free scripted stand-in for trying a model without spending | `dev/bin/fac.py` ("Free and scripted") | default | `$ERGOSTAT_CLAUDE=echo`, `ergostat/session_echo.py` |
| 24 | An agent's seats (`at-once`) are shared by every block it runs, so one role can starve another | `ergostat.yaml` ("was 3, shared by every AI block, so planning got no slot while 3 implementors ran") | should be default | Documented (AGENT-GUIDE:910), but `check` is silent. Add a note when an agent's blocks' pools add up to more than its `at-once` (S) |
| 25 | Long AI runs outlive an engine restart | `ergostat.yaml` ("outlive_engine: true # ... a version switch stops the engine, not the runs under way"); `R/runs-keep-going-without-the-engine.md` ("every restart ... ends all running agents, and their uncommitted work and tokens are lost") | should be default | Built, but `outlive_engine` is `False` by default (`spec/ir.py:1409`), and the guide names it only for daemons. Default it on for ai blocks, or recommend it in §3b (S doc, M default) |
| 26 | A cap on rework rounds over an item's whole life (the kill rule), so a build-and-review loop cannot circle forever | `dev/README.md` ("`kill_after = 6` failed gates ... `build_hours = 12`"); `O/factory.md` ("the second failed gate parks the gap with where it stopped") | should be default | `lease.attempts` counts per take, not send-backs. Add `rework: {most: N, hours: H, to: STATE}` on a materialization, parking with the reason (M) |
| 27 | A retry limit on a counter the fold only sets, never sums, can never be reached | `O/build-failures-counted.md` ("the limit of 6 is unreachable ... 20 refused runs cost $17.95 in one hour") | should be default | Add a check note: a goal, limit or expr compares a field the kind's fold never adds up (M) |
| 28 | Record the context each AI run was given, and how its work turned out | `O/factory.md`, `O/knowledge.md` ("each brief's recorded context lists the knowledge entry ids it carried") | default | `ergostat context RECIPE --budget N --outcomes` (`cli/context_cmd.py`) |
| 29 | A reviewer AI is a fresh session given the definition and the work, never the doer's reasoning | `O/factory.md` ("a fresh session ... never the implementor's reasoning"); `dev/prompts/reviewer.md` ("deliberately disagreeable") | should be default | The modelling reviewer is built this way (`numbers/reviewer.py`), but no guide says it for a user's own AI-does, AI-judges loop. One AGENT-GUIDE paragraph (S) |
| 30 | A research answer is checked: cited files and lines exist, URLs were really opened (read from the transcript) | `R/research-design-queues-research-sources-checked.md` ("says research.answered even when there are none") | should be default | A "sourced answer" guard for ai blocks, offered as a template part (M) |
| 31 | Measure the share of AI money spent on overhead (planning, review) against the work | `O/plan-by-size.md` ("the share of AI money spent on planning is measured") | should be default | A guide note using `ergostat.cost.usd` by block, which exists (S) |

### Stuck, waiting and failing

| # | Lesson | Source (quote) | Status | Where it is, or the proposed change (size) |
|---|---|---|---|---|
| 32 | "Why isn't this done?" answers in one plain line for any item | `R/why-is-it-not-done.md` ("one plain answer to 'why isn't this done?' for any item") | default | `ergostat/why/`, `/api/why`, the item page, AGENT-GUIDE §3m |
| 33 | A goal says met, correcting, stuck or unmeasured, and stuck says where | `R/landing-goal-reads-the-batch.md` ("ergostat has no reason field on a goal") | default | `why/held.py`; 854132a2a ("stuck with why") |
| 34 | What holds everything up, ranked, as the header's first line | `R/what-is-holding-everything-up.md` ("the line in the page's header (`#heldup`, from `/api/status`'s `held_up`)") | should be default | Lost in the port: `/api/status` still sends `held_up`; nothing in `web/ui/src` reads it. A header line or panel kind (S) |
| 35 | A waiting item names what it waits on and that thing's state, and its place in the queue | `O/a-gap-waiting-on-an-unfinished.md`; `R/landing-goal-reads-the-batch.md` ("names its batch and run, or how many batches are ahead") | default | `ergostat held-up`, `why/within.py` |
| 36 | A model must declare what finishes, who takes each state and why items wait; `check` finds states where items wait unexplained | `R/guide-models-that-answer-why.md` ("honest and finished states, relations, who or what takes each state") | default | AGENT-GUIDE §3m, `spec/waits.py` (`wait-unexplained`) |
| 37 | A kind says which of its states are finished; inferring it misreads cyclic kinds | `R/items-kinds-say-which-states-finish.md` ("without it every never-left `ready` read as finished") | default | a kind's `finished:`; the guide never names the key itself. One line in §3m (S) |
| 38 | Whoever parks an item says what it waits for and what ends it, and a program resumes it | `O/park-owns-resume.md` ("A park was a dead end for the process that made it") | should be default | An AGENT-GUIDE pattern: park with `waits_on`/`needs`, a rule-rung resumer, a goal on parks waiting over N hours (S) |
| 39 | A denial must settle its item, or a goal counting "proposed" can never hold | `O/lesson-denied-settles.md` ("a denial changes nothing on the lesson, so the goal can never hold") | should be default | A check finding for a gated state with no exit on `ergostat.actions.denied`, and a MODELLING-WELL line (S–M) |
| 40 | A watcher gated by the goal it feeds never runs when it is needed | `O/manager-sessions.md` ("The watch is a plain `every: 5m` block (no `goal:`)") | should be default | A check finding when a block is gated by a goal whose quantity only that block fills (M) |
| 41 | A block that a goal commands loses its schedule; its tests that call the step directly hid that it never ran | `O/switcher-actually-runs.md` ("0 runs, 29 open requests"; "Tests call `drain.step()` directly, so none noticed") | default (the craft note), should be default (the check) | `spec/craft.py:116` warns. Add to AGENT-GUIDE §3's checks: confirm each block ran in the record (S) |
| 42 | One bad dependency link never stops dispatch | `R/one-bad-link-never-stops-dispatch.md` ("The factory stopped taking any work for 30 minutes") | default | `precedence.cycles`, `leases/dispatch.py`, `spec/watchdog.py` |
| 43 | A shared outage (the tracker, the provider) costs no item an attempt | `R/faults-healthy-pauses-the-queue.md` ("a queue whose shared environment is down waits, and blames no item") | default | `takes: {faults: {healthy:}}`, AGENT-GUIDE:129. The guide could tell people to declare it for every ai block's provider (S) |
| 44 | Failures that cluster on a field hold only that group | `R/faults-hold-by-a-field.md` | default | `faults: {hold-by:}`, `leases/groups.py` |
| 45 | An item given back because the pool is full is put off only briefly, or it loses its rank | `O/pool-full-keeps-its-rank.md` ("that gap is still put off, so a lower-ranked gap takes the slot") | should be default | An AGENT-GUIDE line: a "no room" give-back takes `after:` of 1 m or less; a check note on a long one (S) |
| 46 | A missing prerequisite stops a round before it starts, uncounted, never a silent skip | `O/implementors-can-run-the-four.md` ("A missing browser is a stop with a clear message before the round starts, not a skip") | should be default | An optional `requires:` preflight on a block, nacked uncounted with its reason (M) |
| 47 | Dead letters are never left unseen | `M/building.yaml` ("no gap left a dead letter"); `dev/bin/dead.py` | default | `why/held.py` lists them as stalls |
| 48 | A run that does nothing ends with a recorded reason and a ceiling | `O/a-queue-run-that-lands-nothing.md` ("ends with a recorded reason, not silently") | default | dead-letter parking, AGENT-GUIDE:154 |
| 49 | A run as an item: an end event per outcome, a start event per run, a killed run given back, unknown counts said unknown | `R/merge-batch-is-an-item.md` ("says the counts are unknown, not zero") | should be default | A short block pattern for a runner's items in AGENT-GUIDE (S) |
| 50 | A run whose lease expired is killed (TERM, then KILL), its cost recorded, the item retried | `R/a-run-whose-lease-expired-is.md` | default | `leases/kill.py` |
| 51 | Expire a lease only on a second look after a grace | `R/a-renewing-run-killed-because.md` ("expires a lease only on a second look at the same expiry") | default | `leases/terms.py` |
| 52 | A lease taken while the engine closes is given back; no take once it is stopping | `O/lease-shutdown-race.md`, `R/a-lease-taken-while-the-engine.md` | default | `leases/dispatch.py` |
| 53 | A lease kill reaches detached children and never a reused pid | `O/lease-kill-detached.md` ("survives the kill with parent pid 1") | default | `reap.Watch`, `leases/kill.py`, `leases/gone.py` |
| 54 | Kill the whole process group on cancel or timeout | `K/review-lessons.md` §6 ("A cancel or timeout answers 'done' but the thread, child process or container keeps working") | default | runs, approvers, `leases/kill.py` |
| 55 | A daemon's stderr is one stream for all its runs, so what it swallows is not seen | `R/repair.md` ("what a daemon swallows is still not seen") | should be default | Frame a daemon keeper's log per run (M) |

### Inbox and decisions

| # | Lesson | Source (quote) | Status | Where it is, or the proposed change (size) |
|---|---|---|---|---|
| 56 | A request reads as a sentence: what will happen, to what, who asks and why; the command behind a disclosure | `R/ui-a-request-reads-as-a-sentence...md` ("'{description} {target}, for {item}, asked by {block} because {why}'") | default, partly lost | `inbox/entries.py`, `Decisions.tsx`, d4719a700 ("an inbox entry is fields"). But the card shows "It runs: `<code>`" in the open where it was collapsed. Put the command back behind a disclosure (S) |
| 57 | Approve and Deny name their object ("Approve the push") | `R/ui-approve-and-deny...md` ("'Approve the push', 'Deny the push'") | should be default | Neither `entries.py` nor `Decisions.tsx` names it. Label from the entry's object (S) |
| 58 | An answered entry says what was done, by whom and when | `R/ui-after-i-answer...md` ("'Denied by you at 04:02, reason: …'") | should be default | The card says "Denied: …" without who or when. Add them (S) |
| 59 | Requests that are alike fold into one row with a count and "Deny all" | `R/ui-requests-that-are-alike-fold...md` ("one <details> row '24 stocks have no unit…'") | should be default | Lost in the port: `inbox/entries.py:231` still sends `fold`; `Decisions.tsx` never reads it (M) |
| 60 | The list holds still while you are in it ("3 updates waiting") | `R/ui-the-list-holds-still...md` ("do not reorder or remove rows; show '3 updates waiting'") | should be default | Lost: no `holdStill` in React. Hold rows while hovered or focused (M) |
| 61 | Every entry can be answered; a deny needs a note; a dismissed finding returns only when its part changes | `O/inbox-dismiss.md` ("they stay in the inbox forever as noise") | default | `inbox/answer.py`, `numbers/requests.py` |
| 62 | Faults, status and decisions kept apart; a suggestion appears only once it has a verdict | `R/ui-needs-attention...md`, `R/ui-a-suggestion-appears...md` | default | `Attention.tsx`, `state.py` `diagnosis_in` |
| 63 | A newer ask supersedes an older one of the same kind | `O/switch-drain.md` ("older ones stay waiting in the inbox") | default | `inbox/entries.py:106` |
| 64 | Delivery, escalation, quiet hours and an approval budget (`asks-per-day`) | `O/notify.md` ("human approval should be rare ... but while it is used it must reach the person") | default | `inbox/deliver.py`, `inbox/config.py` |
| 65 | A class always approved is suggested for auto or a lower rung; nothing changes on its own | `O/notify.md` ("Nothing is changed automatically") | default | `inbox/stats.py` |
| 66 | Interventions are a stock that should trend down; silencing one is no fix | `K/decisions.md` ("suppressing one is never counted as a fix") | default | `use: interventions` |
| 67 | Per class of action: asked, approved, denied, waiting, and whether held | `R/ui-per-class-of-action...md` | should be default | The engine counts them (`actions/record.py`, `/api/actions`); no panel shows them. A panel kind (S) |
| 68 | An AI approver needs a positive allowlist guard in code; a denylist was bypassed | `K/decisions.md` ("An AI approver needs a sound positive allowlist ... (a denylist guard was bypassed)") | default | `repair/allow.py` |
| 69 | Approvals move down the ladder after clean answers and back up on a regression (`promote:`) | `R/repair-promote.md` ("worked out from the record each time … never stored") | default for repair, should be default for every gate | `repair/promote.py`. Generalise `promote:` to any `gate:` (L) |
| 70 | Rung answers are counted apart from a person's, so they never count as evidence for auto | `R/repair-lower-rungs.md` | default | `inbox/stats.py` |
| 71 | Actions an AI proposes are checked by a program before they are taken | `O/pipeline-manager.md` ("verified by the program, never taken from the AI") | should be default | Gated actions exist. One AGENT-GUIDE line on verifying an AI's claim by program before acting (S) |

### Modelling and the first model

| # | Lesson | Source (quote) | Status | Where it is, or the proposed change (size) |
|---|---|---|---|---|
| 72 | A judge on a slow record pools its evidence, states its error rate, and says how much more record it needs | `O/the-judge-almost-never-decides.md` ("on the work model nearly every change ended inconclusive") | default | `numbers/judge.py`, `numbers/unmoved.py` |
| 73 | A change whose replay is identical is judged on structure, not left waiting for record | `O/the-judge-almost-never-decides.md` ("not left to wait for record that can never tell it apart") | default | `numbers/scorecard.py` |
| 74 | A noise estimate that separates a replay's bias from the record's noise (9 to 18% false passes) | `O/slowjudge.md` ("Left: a noise estimate that separates a replay's bias from the record's noise") | should be default | Still open (M) |
| 75 | A failed AI call is an error charged its reserve, bounded per item (3, then the owner), the least-failed first | `O/ai-call-failures-are-failures.md` ("one that fails the same way every time was called without end and starved the queue") | default for modelling | `modeller.FAILS` |
| 76 | A disagreeable reviewer of model changes; a second revise is a reject; its misses measured | `O/modelreview.md` | default | `numbers/reviewer.py` |
| 77 | Never propose again what the owner dismissed | `O/groomer-remembers-removed-links.md` ("Thirty minutes later it proposed the same two again") | default | `numbers/redesign_memory.py`, `requests.py` |
| 78 | A stale AI-tier write never overwrites the owner's answer | `O/inbox-dismiss.md` ("a stale tier write `held` over the owner's approval") | default | `requests.move(..., moved=)` |
| 79 | A process is proposed only past a quality floor, else `loop-not-identifiable` says what would identify it | `R/poor-identifications-proposed.md` | default | `numbers/redesign_due.py` |
| 80 | Measure what the diagram claims (`measured-not-caused`) | `O/mended.md` ("The diagram tells a causal story its measurements do not support") | default | `spec/findings.py` |
| 81 | A count held in other stocks is an auxiliary, not a stock | `R/merge-pipeline-stacks-turned-on.md` | default | MODELLING-WELL |
| 82 | Keep a system under about 40 parts of its own | `R/model-split-oversized-systems.md` | default (engine), should be default (doc) | `redesign_due.py` `MOST_PARTS=40`. One sentence in MODELLING-WELL (S) |
| 83 | Check findings pile up where nothing looks (one change added 137) | `O/model-check-ratchet.md` ("Findings then pile up where nothing is looking") | should be default | The measure exists (`ergostat.model.open-findings`). Suggest a goal holding it from rising in MODELLING-WELL (S) |
| 84 | A goal no controller reads is only a measure; a time-in-state alert is raised again only after a whole tolerance | `R/state-times-in-the-loop.md` | should be default | A MODELLING-WELL line, and inbox de-duplication by tolerance (S–M) |
| 85 | A law that must move both ways needs a two-sided goal | `R/the-job-person-steps-and-laws.md` ("a `<=` goal's error is never above 0 … a law on it could only ratchet capacity up") | should be default | A MODELLING-WELL line (S) |
| 86 | A goal's setpoint can name a parameter, not only a literal | `R/regression-quarantine-goals.md` ("only a number is accepted there") | should be default | Let `hold:` take `${param}` (M) |
| 87 | Draft a goal's setpoint from the record's percentiles once, and say where it came from | `O/timer-long-records.md` ("Setpoints are derived from the record once and recorded") | should be default | A MODELLING-WELL line (S) |
| 88 | Time in state, median and p90 over a window, as a goal's measure | `M/times.yaml` ("a ready gap is taken within two hours (median)") | should be default | Sensors offer `oldest` and `age` only. Add `measure: p50 | p90` over exits `within over:` (S) |
| 89 | How many times an item goes round a loop (rework), held by a goal | `O/state-times.md` ("how many times it goes round") | should be default | A built-in re-entry count per item beside time in state (S–M) |
| 90 | Finished work ends in a cumulative stock, so it stays on the diagram | `R/gaps-landed-stock.md` ("landed work leaves the diagram and no running total is shown") | should be default | `cumulative: true` exists. A MODELLING-WELL line (S) |
| 91 | Every goal's gap must close; a gap that closes nothing is a finding | `R/dynamics-every-goal-drawn.md` ("A gap that closes nothing … gets `noFeedback`") | should be default | Drawn, not raised. A `check` finding (S) |
| 92 | Each kind of work gets its own queue and worker | `O/knowledge-queue.md` ("multiple ticket queues and multiple types of workers, each with their own work cycles") | should be default | An AGENT-GUIDE line (S) |
| 93 | Collected events carry the source's own time, not the time they were read | `docs/roadmap/overnight-2026-11-19.md` ("collectors cannot timestamp events with when they happened") | should be default | The store takes `at` (`store.py`), but `collect` has no parameter for it and `intake/envelope.py` stamps `now`. An `at-field:` on `collect` (S) |

### Measures, numbers and guards

| # | Lesson | Source (quote) | Status | Where it is, or the proposed change (size) |
|---|---|---|---|---|
| 94 | A reading that cannot be had is no value, never 0; unknown never reads as healthy | `K/review-lessons.md` §3 ("treated as zero, empty, or fine"); `R/upkeep-record-loops.md` ("A store that cannot count, read as 0, would show the goals met") | default (engine), should be default (doc) | The engine does it everywhere. MODELLING-WELL never tells a user's sensor to: "exit 1 with nothing to count, never print 0" (S) |
| 95 | A controller acting on an unknown reading acts as for the worst case, or not at all | `O/a-block-s-pool-set-by-the-model.md` ("Each of these must not read as the most") | default (engine), should be default (doc) | A MODELLING-WELL rule (S) |
| 96 | Every number that multiplies processes, threads, calls or money has a hard ceiling | `K/review-lessons.md` §4 ("`concurrency: 5000` spawning 5,000 processes") | should be default | An integer `pool:` and a non-warm daemon's `concurrency` still have no maximum (`leases/compile.py`, `daemons/config.py`). A compile maximum or a check note (S) |
| 97 | The machine (CPU, memory, disk, threads) is the real limit; a goal holds heavy blocks while it is busy | `O/resources.md` ("the machine… is what binds, not money"); `O/factory.md` ("the load interlock") | should be default | No `ergostat.host.*` measures exist. Built-in host measures and a guide pattern gating ai pools on them; this Mac has kernel-panicked from thread exhaustion (M) |
| 98 | Order by the record's seq, never by comparing wall times | `K/review-lessons.md` §2 ("Never `>=` on times to mean 'newer'") | default (engine), should be default (doc) | One sentence for user-written sensors in AGENT-GUIDE (S) |
| 99 | A throughput measure counts every attempt, not only the successes | `K/review-lessons.md` §8 ("merges-per-hour counting only runs that merged") | should be default | A MODELLING-WELL review item on survivor bias (S) |
| 100 | Medians over finished items only are survivorship bias; time in state is censored | `O/state-times.md` | default | `itemmetrics.py`, `numbers/survival.py` |
| 101 | A finding must be tested for false alarms on unchanged systems before it ships | `O/identify.md` ("alert 24 of 30 seeds … The finding was dropped") | should be default | A rule for new checks in MODELLING-WELL §5 (S) |
| 102 | Prefer allowlists to denylists for anything called a guard | `K/review-lessons.md` §8 | default | `repair/allow.py`, `sandbox/` |
| 103 | A lesson that can be checked becomes a program, not a prompt | `O/stray-files-gate.md` ("Checkable, so a program, not a lesson") | should be default | A paragraph in AGENT-GUIDE on the refactor path: a repeated reviewer finding gets a rule-rung check (S) |
| 104 | A cheap rule check first; the AI review sampled and advisory, its agreement measured; a review that never catches is retired | `O/plan-review.md` ("Is it a simple check … a simple rule or linting check"); `R/plan-review-removed.md` ("costs about as much as writing the code and gives no value") | should be default | An AGENT-GUIDE pattern, with a measure of each gate's catches (S) |
| 105 | Redefining a measure replaces its old readings, recorded with why | `R/cx-backfill-replace.md` ("Old and new readings left side by side would also be read… as rises and falls") | default (CLI), should be default (doc) | One line in AGENT-GUIDE (S) |
| 106 | Read the status from indexed materializations, never a scan of the record | `R/status-reads-the-projections.md` | default | `spec/materializations.py` |
| 107 | The event log indexes what it is asked (causedby, source) | `R/event-log-indexes-what-it-is-asked.md` ("its cost grows with the record") | default | `segments.py` |
| 108 | A page left open must not grow, measured under throttling | `O/dynamics-open-dom-growth.md` ("`DOM nodes grew by 2717`") | should be default | The test (`tests/test_page_polling.py`) was deleted in 8c75b7e53 and not replaced. A React browser test that DOM nodes and listeners stay bounded over 30 refreshes (M) |
| 109 | The page server drops requests whose client left and bounds its queue | `R/perf-web-requests-never-pile-up.md` ("/api/status gave nothing in 580 s") | default | `web/__init__.py` |
| 110 | Per-machine settings live in an untracked local file | `O/local-settings.md` ("the owner's page went 403") | default | `ergostat.local.yaml` |

### Patterns worth a template

| # | Lesson | Source (quote) | Status | Where it is, or the proposed change (size) |
|---|---|---|---|---|
| 111 | A Supervisor: one AI session sees every standing situation at once, de-duplicated by fingerprint, runs only when something changed or stayed broken, and acts through checked, gated tools | `O/manager-sessions.md` ("The pipeline manager shouldn't work one gap at a time"); `M/manager.yaml` | should be default | An opt-in `use: supervisor` template (L) |
| 112 | Lessons learned become items that the next briefs carry | `O/knowledge.md`, `M/knowledge.yaml` | should be default | An opt-in lessons-into-briefs template; context recipes are the mechanism already (L) |
| 113 | Pools sized by a bound on risk against a tolerance the owner sets | `O/pool-control.md` ("the operator sets an exogenous tolerance for risk") | should be default | A `keep-under` variant on `ergostat.interventions.per-day` (M–L) |
| 114 | A program chooses the work by arithmetic and the AI only does it, never while the day's money is spent | `O/code-health-simplifier.md` ("Choosing the area is arithmetic on evidence, so a program does it") | should be default | A refactor-path example in AGENT-GUIDE (S) |
| 115 | Milestones or phases: only active groups' work is taken | `R/milestone-limits-what-is-built.md` ("A missing milestone counts as not active") | should be default | An opt-in milestone template (M) |
| 116 | Moving down the ladder once a cheaper agent shows it agrees, by replay or shadow runs | `R/changes-without-agents-proposal.md` ("a block's worker can be replaced by a cheaper one once it proves equivalent") | should be default | A shadow-run agreement measure per block (L) |
| 117 | Shipped off: no real work until the owner opens intake | `O/factory.md` ("the factory starts no real work on its own") | default | invariant 12; `tests/test_empty_install.py` |
| 118 | A person's own to-dos, by where they must be done | `R/manual-todo-template.md` | default | `use: todo` |
| 119 | Repair: an AI fixes a failing program in a clone, verified by later runs by seq, reverted on regression | `O/repair2.md`, `R/repair-verify.md` | default | `use: repair`, `ergostat/repair/` |
| 120 | The record's own upkeep drawn as loops | `R/upkeep-record-loops.md` | default | `use: upkeep` |

### Pages (built on the old page; the React port is the question)

| # | Lesson | Source (quote) | Status | Where it is, or the proposed change (size) |
|---|---|---|---|---|
| 121 | A goal's forecast in words, and its scope chart (y with r, u and e) | `R/forecast-sentence-in-words.md` ("leaves a product manager unable to say whether to worry") | should be default | `GoalDetail.tsx`: "Not ported: its scope charts and the forecast ahead"; `scope` is `NotDrawn`. Show `risk.said` as the goal's "Ahead" line (S), draw scope (M) |
| 122 | The Timeline with its calibration ("8 in 10 finished by their p90") and the Items graph | `R/eta-calibration-said-on-the-timeline.md` | should be default | `timeline` and `items-graph` are `NotDrawn` (`panels/kinds/core.tsx:183`), while `web/eta_api.py` still works the calibration out hourly (M) |
| 123 | Closed-loop what-if and the impact of a fix | `O/closedloop.md`, `O/impact.md` | should be default | `/api/forecast`, `/api/whatif-fit`, `/api/impact` are served and unused (M–L) |
| 124 | The Model page's review queue: redesign scorecard, ask for a redesign, accept or dismiss | `O/redesign-rescored-as-the-record-moves.md` | should be default | Endpoints in `web/numbers_api.py`, none called. A model-changes panel kind (M) |
| 125 | A valve's panel lists the items its block holds now, and how many wait | `R/valve-panel-lists-its-leased-items.md`, `O/mended.md` | should be default | `spec/item_sets.py` `leased_by`; not on `PartDetail.tsx` (S–M) |
| 126 | The operating state in force (normal, freeze, maintenance) is shown | `O/operating-states.md` | should be default | Nothing in `web/ui/src` names it. A status line (S) |
| 127 | Parts are shown by their short name inside their own system | `R/parts-belong-to-their-system.md` ("remove the system name from the thing's name if we know the system's name") | should be default | The server writes `shown` (`ergostat/shown.py:30`); the page reads `short` (`layout.ts:27`), which nothing sets (S) |
| 128 | Closed module boxes show their headline measures as sparklines | `R/module-box-sparklines.md` ("it was cool") | should be default | Not in `components/diagram` (M) |
| 129 | Keyboard access and spoken names for the diagram's parts | `R/diagram-roving-focus-and-arrow-keys.md`, `R/ui-everything-clickable...md` | should be default | No tabIndex or key handling on parts; `DESIGN.md:214` still describes it (M) |
| 130 | Flows only, and loop markers on or off | `O/flows-only-closed-systems.md` | should be default | The CSS survives (`style.css:724`); no menu item sets it (S) |
| 131 | Export the model and its loops as Markdown | `R/export-model-and-loops-markdown.md` ("picture yes, model no") | should be default | The route is served (`web/export_api.py`); the menu has only SVG (S) |
| 132 | A remote's items on the Items page | `O/remote-items-record.md` | should be default | `items?remote=` is served; no Items panel asks for it (S) |
| 133 | Dashboard variables and repeated panels | `R/dashboard-variables.md` | should be default | `query/variables.py` is served; no picker (M) |
| 134 | Untrusted library parts are marked on the diagrams | `R/library-diagram-text-marked.md` | should be default | The server sets `untrusted` on nodes; no component shows it (S) |
| 135 | The finish estimate as a clock time no earlier than the critical path | `R/ui-the-finish-estimate...md` | should be default | Was `relations.js`; not in React (S) |
| 136 | The chart families: scatter, phase, heatmap, distribution, frequency | `R/dashboard-new-chart-forms.md` | should be default | Already planned: `docs/DESIGN-BIBLE.md`, Phase 1 |
| 137 | Every place a goal is listed uses the server's one word for it, and one count of goals off | `R/goal-row-one-renderer.md`, `R/headline-one-function-everywhere.md` | default | `state.goal_row`, `state.goals_off` |
| 138 | The window never claims more than the record ("33m recorded") | `R/ui-the-window-in-the-header...md` | default | `/api/status` `recorded`, `Shell.tsx` |
| 139 | A quiet system says "all N goals holding", so healthy is told from not loaded | `R/quiet-system-says-all-holding.md` | default | `state.quiet` |
| 140 | Cost is stated with its unit, or why it is zero ("free stand-in, $0") | `R/ui-cost-is-stated...md` | default | `lib/format.ts` `costText` |

### Factory-only

| # | Lesson | Source (quote) | Status | Note |
|---|---|---|---|---|
| 141 | The definition of done is the branch's first commit, with acceptance tests and a size budget | `K/house-rules.md` ("an overrun needs a written reason") | factory-only | |
| 142 | Two failed reviews park the branch with where it stopped; a fix round answers every finding | `K/house-rules.md`, `K/review-lessons.md` §12 | factory-only | The generic half is 26 |
| 143 | Merge one at a time behind the suites; merge first and verify after, with bisect and revert; batches capped | `M/landing.yaml`, `O/merge-batching.md` | factory-only | |
| 144 | Flake triage: a failure re-run alone; quarantine; main-mend | `R/flake-*`, `R/regression-flake-*` | factory-only | |
| 145 | Tell "my change broke it" from "it was already broken on main" | `O/main-broken.md` | factory-only | The generic half is 43 |
| 146 | Stacked gaps built on their base, reviewed against it, landed bottom up | `R/merge-pipeline-stacks-*` | factory-only | |
| 147 | Never `git stash`; worktrees per agent; destructive git on validated names only | `K/house-rules.md`, `K/review-lessons.md` §11 | factory-only | |
| 148 | Suites one at a time under a thread and memory watchdog; never raise a time bound | `O/fastsuite.md`, `K/house-rules.md` | factory-only | |
| 149 | Check, then write, holding the lock; break each guard and watch its test fail | `K/review-lessons.md` §1, §9 | factory-only | Engine discipline, already applied in the code |
| 150 | Scratch files refused by a program; code-health and complexity measures; the simplifier | `O/stray-files-gate.md`, `O/code-health-*.md` | factory-only | |
| 151 | A branch carrying another's merge is continued once it lands; deferred stays deferred | `K/decisions.md` | factory-only | |
| 152 | Session containers with an egress proxy for the API alone | `dev/README.md` | factory-only | The product has its own sandbox |
| 153 | Upgrade to a new main, switch, health-check, revert | `O/factory.md` ("the upgrader") | factory-only | No `ergostat upgrade` for users yet (L if wanted) |

Counts: **default 55**, **factory-only 13**, **should be default 85** (153 lessons). A row marked "default (engine), should be
default (doc)" is counted as should be default: the code is right, and a user writing their own sensor or model is
not told.

## 2. The should-be-defaults, by value to the owner

The owner runs ergostat on a laptop with AI-agent blocks, daemons and the modelling subsystem drafting materializations from
event feeds. The order below puts first what would have saved them pain this week.

1. **A usage-limit stop is a pause** (6, M). Today a weekly-limit answer comes back as `subtype: success`. The run
   counts as done, or as a failure that burns attempts into dead letters: the factory lost at least six gaps this way
   ("claude: success: You've hit your weekly limit · resets Nov 24"). Hold every AI block until the reset, give the
   lease back uncounted, and say "the AI is held till 14:00" in the status.
2. **Every ai block runs as a session, its transcript shown as the conversation** (1, 2, 3; M + M + S). This is the
   invisible-AI-sessions pain. The fold exists and the built-in kind exists, but a plain block makes no session item,
   and the React page has no view of a conversation at all (lost from 629c72e2c). Route the block through
   `ergostat session`, relate the session to its item, and add a conversation panel kind.
3. **An AI block without a money bound is a `check` finding, and a spend not read closes the gates** (16, 17; S + S).
   Without `budget:`, a block's `claude -p` runs uncapped and nothing says so. The guide's own `ai-budget` example acts
   on a stale reading.
4. **AI runs default to an hour's timeout** (4, S). The block default of 300 s kills a real session at five minutes,
   and the guide's ai examples never set `timeout:`.
5. **What holds everything up, on the page** (34, S). This is the unclear-stuck-states pain. The engine ranks it
   already (`held_up` on `/api/status`), and the React header never reads it. Together with 38 (a park names what
   ends it, S), 39 (a denial settles its item, S–M) and 40 (a watcher gated by its own goal, M), a stuck loop always
   says where.
6. **Refused tool calls are counted, and the session is told what to do about them** (8, 9; S + S). This is the
   cheapest guard against an AI block that silently does nothing. It cost the factory nine parked gaps with their work
   done.
7. **The inbox reads in words and holds still** (56 to 60; S, S, S, M, M). This is the unreadable-inbox pain:
   - "Approve the push", not "Approve";
   - "Denied by you at 04:02";
   - the command behind a disclosure;
   - alike requests folded with "Deny all" (the server sends `fold` already);
   - the list holding still while you read it.
8. **Host CPU, memory, disk and threads as built-in measures, gating AI pools** (97, M). On a laptop the machine binds
   before money does, and this one has kernel-panicked three times. A goal on threads held below a ceiling is the
   load interlock the factory had from its first day.
9. **Kept transcripts scrubbed, capped and pruned** (11, 12; S + S). Today they are copied whole and never removed: a
   secret leak, and a cost that grows with the record (the long-run slowdown).
10. **A rework cap over an item's life, and a check for limits that can never be reached** (26, 27; M + M). An AI
    build-and-review loop otherwise circles at its full cost: "20 refused runs cost $17.95 in one hour".

After those ten, in order:

- Long AI runs outlive an engine restart by default (25).
- The test that a page left open does not grow (108), the guard for the long-run slowdown.
- The goal's forecast in words (121).
- The operating state shown (126).
- The short-name mismatch on the diagram (127).
- `at-once` starvation as a check note (24).
- A provider outage classified automatically (7).
- Collected events stamped with the source's time (93): it matters to modelling, which drafts from event feeds and
  reads their timing.
- The doc lines on unknown versus zero, seq order, survivor bias, two-sided goals, cumulative done stocks and setpoints
  from the record (94, 95, 98, 99, 85, 90, 87). Each is S, and each changes what a modeller writes.
- The lost page features, chiefly the Timeline (122), the model-changes queue (124) and keyboard access (129).
- The templates (111 to 116), which a user opts into.

On the **8-hour wait for a first model**: the factory's answers to a judge that waits for record are already defaults
(72, 73: structure judged when the replay cannot tell, "needs about N more record" said). The rule tier drafts a
materialization's chain without AI. The rest of the wait is the drafter, which is AI and off until `ai: true`, and the
judge's horizon. The record has no further factory lesson that shortens it. What would help is 93: events stamped with
their own time give the judge record at once rather than as it accrues.

## 3. Learned, then contradicted or forgotten

Each of these was built or written down by the factory and has since been lost, or is contradicted by the product as
it stands. Most were lost in the React port: commit 8ce5e040d (2026-11-25, "the old page removed") and its test
clean-up, 8c75b7e53. That port's own message names three removals as the owner's decision: the Model, Check and Guide
pages, the project list, and `ergostat snapshot`. Those are not listed here.

1. **The AI conversation view.** Built in 629c72e2c, "Files on items shown as what they are": Markdown, code, and
   Claude Code transcripts as conversations (`static/pages.js` `conversation()`). Removed with the old page. The
   factory's own model still says `transcript: claude-session  # ... shown as the conversation` (`ergostat.yaml`),
   which no page does now. Only the `.convo` CSS is left.
2. **The page-growth test.** `tests/test_page_polling.py` (5a670496b, hardened by `O/dynamics-open-dom-growth.md`:
   "DOM nodes grew by 2717") checked that DOM nodes and listeners stay bounded over 30 refreshes. It was deleted in
   8c75b7e53. No React test reads DOM growth, while the owner's long-run slowdown is "a bug now".
3. **The factory's browser suite.** 8c75b7e53 cut `dev/factory.toml`'s `browser =` from six files to
   `tests/test_react_pages.py` alone. Ten React Playwright files (`test_react_panels_*`, `test_react_overview` and
   others) `importorskip` playwright, so they skip in the unit run and are in no browser list: the factory never runs
   them. `K/house-rules.md` and `K/review-lessons.md` §7 still say "the four browser files".
4. **Inbox folding and "Deny all".** In the old `static/diagram.js`, tested by the deleted `tests/test_inbox_page.py`.
   The server still sends `fold` (`inbox/entries.py:231-241`); `Decisions.tsx` ignores it.
5. **What holds everything up, in the header.** `R/what-is-holding-everything-up.md` built `#heldup` from
   `/api/status`'s `held_up`. The field is still sent, and nothing reads it.
6. **"Approve the push", "Denied by you at 04:02", and the list holding still** (`R/ui-approve-and-deny...md`,
   `R/ui-after-i-answer...md`, `R/ui-the-list-holds-still...md`). All three were built on the old page and are not in
   `Decisions.tsx`.
7. **Keyboard navigation and spoken names on the diagram.** These were `static/keys.js` and sdSpoken/bdSpoken, with
   `tests/test_keyboard_story.py`, all deleted in 8ce5e040d. No part has a tabIndex or a key handler now. `DESIGN.md:214-252`
   still describes them as built.
8. **Drag and pin parts, the marquee, and the split second pane** (`static/interact.js`, `places.js`, `split.js`).
   `usePanZoom.ts` says it works "without the marquee, the drags of parts". `DESIGN.md:220-261` still describes them.
9. **The layout-rule detectors.** `tests/layout_geometry.js` and `tests/layout_corpus.py` were deleted in 8c75b7e53.
   `docs/layout-rules.md` admits "reading the React diagram's geometry is not written yet", so the two critical rules
   (flow excursion, line through a part) go unchecked. `O/fastroute.md`'s grouped routing went with `avoid.js`.
10. **The goal's scope chart and forecast, the Timeline and the Items graph.** Three panel kinds stand as `NotDrawn`
    (`panels/kinds/core.tsx:182-184`). Meanwhile `web/eta_api.py` still works out the "8 in 10 by their p90" calibration
    every hour, and no one sees it.
11. **Loop control charts**: step response, Bode, margins and MathML equations (`static/control.js`, `equations.js`).
    These are gone. `DESIGN.md:372` and `MODEL-TOOLS.md:535` describe them, and `MODEL-TOOLS.md` still sends readers to
    "Model page → Changes to review", a page that no longer exists.
12. **Calibration wording.** "the record so far rejects <declared> but cannot yet settle a value" and "no movement in
    <span>" were built in `static/dynamics.js`, `equations.js` (`R/ui-a-flow-with-no-value...md`). Neither is in React,
    and the server still says "Nothing says the value…" (`numbers/identify.py:185`).
13. **Short names inside a system's box.** Built server side (`ergostat/shown.py` writes `shown`). The React layout
    reads `short` (`layout.ts:27`), which nothing sets, so full names are drawn.
14. **"No new pages or panels in the UI."** `K/house-rules.md` still says it, and `K/decisions.md` says "New ideas are
    shown by modelling them, not by new UI". The page is now 60+ panel kinds by the owner's rule (CLAUDE.md, the
    Design Bible). knowledge-sync still feeds the old rule into every implementor's brief.
15. **"AI inside ergostat runs on haiku by default."** `K/house-rules.md` says so, but `ergostat session` defaults to
    `sonnet` (`session.py:426`, since 374b9c6a0).
16. **The daily cap.** `dev/README.md` says it is "$40 a day"; `M/budget.yaml` holds `<= 3000`.
17. **The modeller's calls and `budget:`.** AGENT-GUIDE says at line 636 that they are outside it, and at line 657
    that they reserve from it.
18. **A built-in that was finished in one half only.** `ergostat/library/run/conformance_lists.py` (138 lines) is
    imported by nothing: its runner and lists were parked by the AI usage limit (lesson 6) and never resumed. Its
    template also has no flow for `superseded`, so an item leaving `open-failures` that way has no flow out
    (`R/repair-traces.md`).
19. **A live bug a record left for later.** `R/the-control-spike-s-gate-cost.md` patched only its test. Closed-loop
    what-ifs still crash on any model with a `per:` goal, because `closedloop.Shadow` never sets `self.per`, which
    `Engine.goals` reads (`spec/engine.py:361`).

Removed on purpose, so not forgotten: the `analysis` and `model` data sources (3ab853cc7, the owner's two-stores
decision), with the Bode and Nyquist sources they fed; the offline snapshot; the external-controller "retuned"
finding, dropped for false alarms (`O/identify.md`).
