# Proposal (review 2): coverage counts what is so

Status: **proposed** (2026-12-07, the page solver's visual review), off by default: the family `coverage counts what
is so` in `ergostat/layout/z3page.py` (read by `coverage` and `coverage_at`), listed as proposed in
docs/SOLVER-RULES.md and docs/solver/THRESHOLDS.md. For a review by someone else, then the owner.

## The principle

A page is filled with what its data says, not with what it fails to say. The coverage aspirations (the page's and the
first screen's share of the takeaways' importance, raised a step at a time until no page reaches the next) count only
takeaways drawn from data: never an absence ("its own held steady", "none of 20 items off", "router-spend is 0" over a
flat window), a list's bare size ("7 parts", existence, the owner's option (c)), or a list of ids.

## Why the facts and rules cannot say it today

The facts already weigh these low (an absence takes half its kind's base and a raw record's role, 1.25-2.5; existence
is 0.1). But there are many of them: on `$system` 78 of 260 propositions are absences (38), bare sizes (33) or lists of ids (7) (the ledger, review/c4), and the page's
coverage aspiration sums their importance with the rest. Raising coverage by 10 % steps then pulls in panels whose
only takeaways are absences: a full-width chart of two flat zeros (cost "its own 0, modelling 0", 12 wide, 326 px), a
flat "objects routed-ticket 0" chart, "readers 0", "compared 0" sparklines (review/c3 shots of `$system` and the
projection page). The importance of each is right; what is wrong is that coverage treats "nothing happened here" as
content to cover. The owner (2026-12-06): an empty-state panel is not information; the textbook page: no empty or
lonely panels.

## Formula

`coverage(first)` and `coverage_at(first, lvl)` sum over the takeaways with `content` not in {absence, existence,
identifier}. Nothing else changes: those takeaways still count for `conveys something`, `said once` and the first
screen's preferences, and a panel that holds one beside a data takeaway is weighed by that.

## What it could make worse

- A page whose data is all quiet (every series flat, nothing off) has little to cover: its aspirations are met by
  fewer panels and it is shorter. That is the intent, but a reader who wants to see "all quiet" drawn gets less of it.
  "All goals met" is an absence too: the goals' panel then stands by its data takeaways (values against setpoints).
- An absence that matters ("no runs in the window" when runs are expected) is not covered. Such a case is a surprise
  and should be a takeaway with its own surprise (a fact), not an absence.

## Evidence

The owner's captured `$system` body solved offline with the family off and on (`review/tools/resolve.py`): appended
below.

Measured (the owner's captured `$system` body, 80 candidates, the page's own 1408 px grid, solved offline one after
the other on a busy machine, 2026-12-07):

| | off (today) | on |
|---|---|---|
| solve | 239 s (the budget spent: "no holes" and "fits" given up, the packer's spill fallback) | 118 s |
| first screen's holes | 19.8 % | 0.2 % |
| importance on the first screen | 47.2 | 86.0 |
| page length | 3,982 px | 4,157 px |

The off run is not a clean baseline: it ran out of time, and the run before it, on a quieter machine and a 1150 px
grid, reached 99.4 on the first screen with 8.8 % holes in 237 s. What the numbers do show is that the aspirations
reach their levels sooner when they count fewer, data-only takeaways (118 s against 237-239 s), and the first screen
is filled with what the data says. To be measured again on a quiet machine.

## Across the five pages (2026-12-07, clean budgets)

On the five pages, against today (off), each solved from the page's own captured facts (1440 wide) with the speed
agent's work budgets (f40e9711e), both arms the same budget (this replaces the busy-machine numbers above as the
baseline). Better: the projection page 15 → 6 panels, 1,457 → 358 px, its first screen on little 62 → 35 %; program
88 → 74 %, first-screen importance 38.3 → 49.9; stocks 3,031 → 680 px; $system and goal solve 3x faster (162 → 58 s,
163 → 54 s). Worse: program's solve 3.5 → 246 s; first-screen importance falls where the absences were most of it
($system 95.8 → 89.3, stocks 80.8 → 76.1, projection 57.6 → 48.8).

| page | arm | solve s | given up | panels | first-screen importance | first screen on little | page px | first-screen holes |
|---|---|---|---|---|---|---|---|---|
| system | off | 162.4 | no holes | 32 | 95.8 | 1 % | 4425 | 0.6 % |
| system | review-2 | 57.6 | – | 25 | 89.3 | 0 % | 4116 | 3.1 % |
| projection | off | 0.4 | – | 15 | 57.6 | 62 % | 1457 | 4.7 % |
| projection | review-2 | 0.7 | – | 6 | 48.8 | 35 % | 358 | 1.8 % |
| program | off | 3.5 | – | 19 | 38.3 | 88 % | 2742 | 3.5 % |
| program | review-2 | 246.2 | – | 7 | 49.9 | 74 % | 2335 | 3.8 % |
| goal | off | 163.4 | fits | 26 | 57.2 | 9 % | 3678 | 1.1 % |
| goal | review-2 | 54.0 | fits | 16 | 55.3 | 16 % | 2612 | 1.2 % |
| stocks | off | 0.6 | – | 15 | 80.8 | 42 % | 3031 | 2.3 % |
| stocks | review-2 | 0.6 | – | 11 | 76.1 | 35 % | 680 | 1.5 % |

## Review

(For a reviewer other than the author.)
