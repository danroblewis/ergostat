# Finding: the voting objective counts a folded answer as half answered; the eye model counts it as not seen

A finding from the explain view (2026-12-06), recorded for the owner. It is **not a fix**: the solver's rules change
only by a written proposal the owner decides (invariant 14, `docs/SOLVER-RULES.md`). The finding says what the
solver is given today and where that disagrees with the models it is meant to approximate.

## What was seen

The Query page for `$system` on the aws-sim demo ("chirp"), solved at 1280 px in the default (weighted) scoring. Its
base query offers 12 sections, which become 8 questions after grouping. The solver drew **2** of them (Control, and
Items: ticket), folded 5 into "More in this slice" (Dynamics, Parts, Runs, Events, Readings) and left 5 off. The
explain overlay's summary then said, from the M2 gaze model: **"6 in 10 readers would not look at a question's
answer in a glance (m2.reach)"**.

The question weights (from `questionsOf`, each the best answering panel's importance; Σ w = 8.48):

| question | weight | on the page |
|---|---|---|
| control | 1.92 | shown |
| dynamics | 1.71 | folded |
| items | 1.30 | shown |
| parts | 1.00 | folded |
| runs | 1.00 | folded |
| events | 0.80 | folded |
| readings | 0.75 | folded |
| process | 0 | nothing to draw |

So the second most important question, Dynamics, is one gesture away. Five of the seven questions with something to
show are not on the page.

## Why the solver chose it

The trace (`window.__ergostatLayout.trace`, kept with this finding as a JSON in the session's scratchpad) gives the
chosen layout's score as 8.44 demerits:

- length 3.00
- coverage 2.50
- stretch 1.46
- hidden 1.30
- the rest small

Each folded question's counterfactual "with it on the page" costs more than it gains:

- Dynamics: +1.6. Stretched past its content +1.2, position +0.6, and coverage falls by only 0.5.
- Parts: +3.2. Stretch +1.7, hidden +1.6.
- Runs: +2.3. Hidden +1.6, stretch +1.0.
- Events: +1.5. Stretch +1.0, hidden +0.7.

The placeholder `coverage` term (terms.ts) is the only voting term that prices a question being unanswered.
It prices one in two ways that make folding cheap:

1. **A folded answer counts as half answered** (`0.5 × of(d.folded) / best`). Unfolding a question gains at most 0.5.
2. **Every question counts the same**: 1 − got, summed, with no question weight. Dynamics (w 1.71) is worth no more
   than Readings (w 0.75).

The space terms are scaled by area and by importance (`stretch` weight 3, `hidden` × importance, `position` weight
10). So a full-width panel that does not fill its width usually costs more than half a question.

## What the models say instead

The reader models count a question with no answering panel on the grid (folded or absent) as **not found**. They are
computed on every solved page but do not vote yet:

| term | status | value here | reading |
|---|---|---|---|
| m2.reach | component-validated | 5.46 | Σ w_q × P(missed in a 15-fixation glance): dynamics, parts, runs, events 100% missed; items 14% |
| m2.ttff | component-validated | 88.5 | each folded question spends the whole glance budget (15 fixations) |
| m8.unfold | proposed | 5.26 | "answered better behind an unfold": dynamics, parts, runs, events, readings |
| m8.coverage | proposed | 1.13 | "covers 2.09 of 8.48" |

At the exchange rate's prior (λ_E = 10 fixation-equivalents per miss, registry.ts `EXCHANGE`), m2.reach alone prices
folding Dynamics at about 1.71 × 10 = 17 fixation-equivalents. The voting placeholder prices it at 0.5 demerits.

## What this suggests (for a proposal, not done here)

- The disagreement is in **inputs and rules, not the page**: no special case for the Query page would be right
  (invariant 14). The candidates are the general ones:
  - the coverage placeholder's half credit for a folded answer, and its unweighted sum over questions;
  - or admitting the reader models that already price a folded answer (m2.reach, m8.coverage, m8.unfold) to replace
    `coverage`, which is what their `replaces` lists are for.
- The judging work (`scripts/page_judge`) can settle it with the owner's picks: the page as solved against the
  same page with Dynamics unfolded.
- A check of the explain view itself: the summary's "6 in 10 readers" is m2.reach's Σ w_q p_q / Σ w_q. It counts
  a folded question as missed by every reader in a glance, which is the model's definition of a glance (no
  unfolding gesture inside it), not a measured rate.
