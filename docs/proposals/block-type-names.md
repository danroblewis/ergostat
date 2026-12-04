# Block types whose name is not what they do: an audit

2026-12-04. Asked with `type: emit` (SPEC §9.3, *Saying an event*): the owner found `type: program` with `emit:` and no
`run:` confusing ("I can't tell what the program is"). That is fixed: an emit block is `type: emit`, an *event rule*,
as the built-ins are *signal rules*. This note goes through every other block type and how the repository uses it
(examples/, ergostat/library/templates, research/, dev/model, tests' fixtures: 303 `program`, 26 `judge`, 21 `ai`,
18 `expr`, 18 `person`, 13 `external`, 8 `emit`, a few built-ins) and lists where a block's `type` names something
other than what it does. Nothing here is changed; each has a recommendation for the owner.

## 1. `external` with no agent: three rungs for one block (a bug, not only a name)

An `external` block with no agent is shown as `program` by the model query and the agents' pages (spec/legacy.py
`KIND["external"] = "program"`), as `external` (not a rung) by `claims/record.py rung_of` and so by a run's and an
inbox entry's rung, and with no rung by the Blocks view (`blockdiagram.py tier`). Also `KIND_OF_TYPE["external"] =
"program"` gives it a program's lease terms. Measured on a one-block model: `claims external | model query program |
diagram none`.

**Recommend:** one answer everywhere. An external block with no agent of a declared kind has no known rung: say
"not known" (invariant 4 asks for the rung, so `check` could ask for `agent:` with a kind on an external block that
acts in a loop). Small; fix with a test that the three places agree, as `type: emit` now does.

## 2. `judge`: a role's name on a program (or a narrow AI)

`judge` is listed with the built-ins, which are otherwise signal rules, but it is a program (`builtin_rung`), or a
narrow AI when an intent judge names a model; and `judge: model` (changes to the model, §12e) and `judge: intent`
(finished work, §12i) take different keys and do different work under one type. Inside the code, `Block.ruled` is
true for a judge although its rung is program, so "ruled" reads as "a rule" where it means "computed by ergostat".

**Recommend:** keep `type: judge` (26 uses, all in the modelling templates and one fixture, and the word is the
owner's), but (a) say in SPEC §9.2 that it is not a rule: a built-in program, or a narrow AI with a model; (b) rename
`Block.ruled` to `Block.computed` (code only). A later split into two types (`judge-model`, `judge-intent`) is only
worth it if the intent judge grows further apart.

## 3. `type: program` filled by a rule (drafted rules, the page rule)

A drafted rule candidate (ergostat/ladder/draft/offer.py) is written `type: program`, `agent: <a rule agent>`, `run:
python -m ergostat.ladder.draft.rule drafted/ROLE.rule.json`; the modelling template's `page-rule` is `type: program`
on the `saved-pages` agent (kind rule). The rung says rule (from the agent, invariant 3) while the type says program,
and a reader opening the block finds a command that interprets a JSON file: the same confusion as the old emit form.

**Recommend:** when a drafted rule only maps what started it to one event, draft it as `type: emit` (no process, no
sandbox needed, its trace is the rule's). For a rule that needs a table or a decision list, consider a `type: rule`
(a rule file evaluated in ergostat's process, as `emit` is) before more of them are drafted. The page rule can stay a
program on a rule agent: it is ergostat's own code.

## 4. `ai` blocks whose `run:` is mostly a program

16 `ai` blocks name a wrapper in `run:` (dev/model: groomer, implementor, reviewer, planner, join-judge, researcher,
pipeline-manager; the modelling template's modeller, drafter, redesigner, model-reviewer, query-drafter, page-adapter,
page-drafter; repair-fix). Several do deterministic work around one AI step (the groomer: an AI's proposal, then the
solver ranks it and asks it as a gated action). The type is honest (an AI session runs) but the block's rung hides the
program part, which is the part that could move down the ladder.

**Recommend:** no rename. Treat these as candidates for role decomposition (docs/proposals/role-decomposition.md):
split the program part into its own `program` block and leave the `ai` block the AI step alone.

*The sixteen, with a split for later* (2026-12-04; nothing changed, invariant 12: the owner decides each). In each, the
part before or after the session is deterministic and could be a `program` block of its own (feeding, or fed by, an
`ai` block that is the session alone); the program part is what can move down the ladder.

| Block | Where | The program part (its own `program` block) | The AI step left |
|---|---|---|---|
| `groomer` | dev/model/backlog.yaml (`dev/bin/backlog.py groom`) | the solver's ranking of the proposal and asking it as `groom-backlog` (`backlog.py propose`/`apply` exist already) | the session's proposal (dependencies, value, size, risk, closes, splits) |
| `implementor` | dev/model/building.yaml (`dev/bin/implement.py`) | before: the clone, the definition committed, main or the stack merged in, the hook; after: the strays and findings gates, the fast suites, the triage of failures, the bundle | the session building the gap |
| `reviewer` | dev/model/building.yaml (`dev/bin/review.py`) | the mechanical gates (the definition unchanged, the size budget) and the kill rule; recording the review and moving the gap | the session's verdict and findings |
| `planner` | dev/model/knowledge.yaml (`dev/bin/plan.py`) | the size class (an S gap has no session already), the plan lint, the definition written and the gap made ready | the session writing the definition, split or questions |
| `join-judge` | dev/model/knowledge.yaml (`plan.py join`) | a sub-gap it cannot read is short with no session (already so); the merge or the re-split by the verdict | the session's covered/short verdict |
| `researcher` | dev/model/knowledge.yaml (`dev/bin/research.py`) | the source check (a path at the sha, a URL opened), unsourced and dead-letter, the finding proposed | the session's report |
| `pipeline-manager` | dev/model/manager.yaml (`dev/bin/manager.py`) | the brief assembled from the triggers, and each `manage.py` call run through its own checks | the session's reading of the pipeline and its calls |
| `modeller` | modelling template (`modelling ai`) | grouping the requests (near each other, failed ones alone), the spend check, holding answers to the rule tier's checks | one call per group |
| `drafter` | modelling template (`modelling draft`) | trying each draft on the record and reviewing it, proposing it for the owner | drafting the projections |
| `redesigner` | modelling template (`modelling redesign`) | when it is due (`--when`), the change set checked and written on approval | the proposal for a system |
| `model-reviewer` | modelling template (`modelling review`) | which changes are due a review, `--most`, applying pass/back/reject | the senior modeller's reading |
| `query-drafter` | modelling template (`modelling query`) | running each tried query and checking it against the kind chosen | drafting the query |
| `page-adapter` | modelling template (`modelling page --rung narrow-ai`) | finding the nearby page kept, checking the panels | adapting the page (a narrow AI already) |
| `page-drafter` | modelling template (`modelling page --rung ai`) | running and checking each panel | drafting the page |
| `repair-fix` | repair template (`python -m ergostat.repair fix`) | the clone, the trial on the failing input, the impact on tests, proposing the change | the fix itself |
| `improver` | tests/fixtures/modelling-hand-wired.yaml (`bin/improver.py`) | a fixture of the hand-wired modelling model: as the template's improver (finding 5's `rung` parameter) | its session |

The `modelling` ones are another agent's (modelling2/3 are being worked on), and the factory's are dev/model's: each
split is a model change for its owner, through role decomposition's phases, not a rename.

## 5. A template's `rung` parameter picks the block's `type`

keep-under, respond-to and the modelling template's improver write `type: ${rung}`, with `rung` a parameter of type
`rung` taking program, ai, person or external (steps picks `ai` or `program` by whether a step has a prompt). So the parameter named "rung" chooses a mechanism, and cannot
choose the rungs a type does not name (narrow-ai, decision, rule); and `external` is offered as a rung.

**Recommend:** rename the parameter's type to `block-type` (its values are types), or let it take the rung words and
expand to a type and an agent of that kind (narrow-ai: `type: ai` on a narrow-ai agent; rule: `type: emit` where the
block only says an event). The second matches invariant 5 better.

## 6. Collectors are `program` blocks that only measure

The feeds (aws-sim's ten `*-feed` blocks, modelling3-farm's, story1's: 26 with `daemon:`) only record what happened
outside: by role they are sensors (measure, never act: invariant 2), and the model query already calls them
`collector`s (modelquery/node.py). Their type, `program`, is accurate about the mechanism; what misleads is that they
are counted and drawn among the blocks, which are the acting parts.

**Recommend:** no type change. Have `check` and the views derive the role (`collector`: a program block that moves no
flow and only records events) the way the model query does, so they are not counted as actuators.

## 7. The built-in `budget`: an error budget, beside the AI budget

`type: budget` sets a check level from an *error budget* (regressions allowed, §9.2), while everywhere else a budget
is what the AI may spend (`budgets:`, `ergostat.cost.*`, the model query's `budget` kind of node, `budget.ai-daily`).
One use in the repository (dev/model/landing.yaml).

**Recommend:** rename to `error-budget`, read the old name with a note and migrate it, as `type: emit` did.

## 8. Built-ins whose names are right

`expr`, `onoff` (also `when: met`), `compare`, `select`, `lookup`, `schedule`, `limit`, `delay`, `timer`, `counter`,
`alarm`, `difference`, `sample` (sample-and-hold), `integral`, `anneal`, `cusum` are each named by their mechanism, as
a control text names them. `filter` is a low-pass filter (a moving mean or an exponential one); in ergostat "filter"
also means a `where:` on items, but in a block's place the control meaning is the one read, so keep it and say
"low-pass" in its §9.2 row. `person` and `program` with `run:` are what they say; `program` with `daemon:` hands its
runs to a long-lived program, still a program.
