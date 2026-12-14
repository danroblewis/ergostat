# Proposal: the solver's weights from the owner's picks

Status: a proposal (invariant 14). The method and its tools only; no weight is changed by it. The numbers it proposes
are written after the owner has picked, as a file beside his picks, and come to him to decide.

## Why

Invariant 14 (NOTES.md, the owner, 2026-12-06): "Our work is to provide the right information (constraint variables,
inputs) and the right rules (flexible general rules about good design and good experience), and we are only able to
verify that the outcomes are something that look good to us." The owner is the judge of good. The rules (the terms of
`ergostat/web/ui/src/lib/layout/terms.ts`) are mostly fixed; what is left free is how much each one counts, its weight.
Today those weights were set by hand, one correction at a time. This proposal makes his judgement of outcomes the
evidence the weights are set from, and makes every weight change traceable to the picks that moved it.

What it does not do: add, remove or change a term (a rule), add a special case, or change anything for one page. A
pick can only move a weight; a term his picks contradict is reported, and what to do about it (a better rule, a
missing fact) is a proposal of its own.

## The loop

1. **Variants.** For a set of real pages (the Overview, the Query page on a few base queries such as `$system`, a goal,
   a materialization, and a design's other pages, on a copy of `examples/aws-sim` and of another example with live data),
   the page is loaded once and what the solver is given is captured: each panel's facts, the width, the fold, the
   YAML's links. That page is solved again in node under many weight vectors: the current weights; each term's weight
   times 4 and divided by 4, one term at a time; and random mixes (each weight times a log-normal factor). Only the
   weights change; the terms are the shipped ones. Many vectors give the same layout; each distinct layout is kept
   once, drawn in the browser by the shipped page (a build with one hook that sets the weights; never committed), and
   screenshotted whole at 1280 wide in the light theme. Its term values, as the page drew it, are recorded. The page as
   its YAML lays it out (the hand-built page) is one more contestant, for reference; on a dashboard its term values are
   the critic's (`solve.ts` `critic`), the same terms.
2. **Picks.** A small private page shows two layouts of the same page side by side, unlabelled, in random order, each
   scrollable whole. He picks left, right, or "same / can't tell", with an optional line of why. Keys: left and right
   arrows, `s`, `/` for the why, `u` to undo. Picks are appended to `picks.jsonl` (an undo is a record of its own).
3. **Which pair next.** The pair that would tell most: the model's expected information about the weights, which is
   highest where the two layouts differ most in the terms whose weights are least certain and where the current
   model is least sure which he would pick (p(1-p)). The pages are taken in turn; no pair is shown twice; every eighth
   pair sets the hand-built page against the current weights' layout.
4. **The fit**, below, after a session or at any time; its output is a proposed weight vector in a file and a report.

## The model

A pick compares two layouts A and B of one page, with term values (demerits) x_A and x_B. The solver prefers the one
with the smaller weighted sum; the model says the owner does too, with noise:

    P(he picks A over B) = sigmoid( beta * sum over terms t of  w0_t * exp(theta_t) * (x_B,t - x_A,t) )

This is a Bradley-Terry model whose strength is the solver's own score (equivalently, a logistic regression on the
term-value differences). `w0` is the current weights. `exp(theta_t)` is the factor his picks move term t's weight by.
`beta` is how sharply the weighted score separates his picks (his noise): it is not a weight, since the solver's choice
is the same when every weight is scaled, so the proposed weights are rescaled to the current ones' geometric mean.

- **Prior at the current weights.** theta_t ~ Normal(0, 0.7^2): with no picks every weight stays where it is; a factor
  of two is about one standard deviation, so moving a weight needs several picks that agree. This is the
  regularisation: a term that no pick differed in keeps its weight exactly ("no evidence").
- **Weights stay positive.** A demerit never becomes a merit by fitting: that would change what the rule says, which
  is the owner's to decide (a proposal of its own), not a weight.
- **Same / can't tell** counts as half a pick each way: evidence that the two are closer than the score says.
- **Fitted** by maximum a posteriori (gradient ascent); each factor's uncertainty by the Laplace approximation (the
  inverse of the log-posterior's curvature).

## What the report says

- How often the **current weights** already pick his side, and whether that is better than chance.
- For each term: its weight now, the proposed weight and factor with its uncertainty, how many decisive picks
  differed in it and in how many he took the side it prefers, and a verdict: *wants it weighed more* or *less* (the
  factor is more than two standard deviations from one), *supported* or *contradicted* (on its own, it agrees with him
  more or less often than chance, at p < 0.05, over at least 8 picks), *not settled*, or *no evidence*. A term his
  picks contradict is a finding about the rule, not a weight to push to zero: it goes back as a question about the rule
  or about a missing fact (invariant 14: a bad outcome sends us back to an input or a rule).
- **Held-out accuracy**: five-fold cross-validation on the decisive picks, the fitted weights against the current
  weights against chance. A proposal whose held-out accuracy is no better than the current weights' is not made.
- His lines of why, beside the numbers: often they name what no term counts, which is evidence for a fact or a rule.

## How many picks

`fit.py --simulate` answers it on the real pool: simulated judges whose weights are the current ones each moved by a
random factor of the prior's size pick through the same pair selection, and the fit's agreement with each judge's
weights (rank correlation, on the terms the pool varies) and its held-out accuracy (against the judge's own ceiling)
are reported by the number of picks. On the first pool (9 of its pages, 476 pairs; 6 simulated judges, each a
fairly consistent one):

| picks | rank agreement with the judge's weights | held-out accuracy | the judge's own ceiling |
|---|---|---|---|
| 10 | 0.49 | 76% | 89% |
| 20 | 0.53 | 80% | 89% |
| 40 | 0.66 | 86% | 89% |
| 80 | 0.72 | 88% | 89% |
| 160 | 0.72 | 88% | 88% |

So about 40 picks say most of what this pool can say and 80 nearly all of it; beyond that the pool, not the picks, is
the limit (terms that few variants differ in stay uncertain: a richer pool is the next step, not more picks). A real
judge is noisier than the simulated one and says "can't tell" more often, so the owner's numbers will need perhaps
twice as many. The first sessions mostly say whether the current weights already agree with him.

## Limits

- The pool is only as varied as the weights make it: a term no variant differs in cannot be learnt (stability is
  always zero here, since a judged page has no last layout).
- The live pages' data move between loads, so two variants of one page may differ slightly in their answers; each
  variant's values are those of the layout as it was drawn.
- On the Query page, the hand arrangement has no term values (the critic runs on dashboards), so those pairs are shown
  for reference and not fitted.
- The screenshots are static: what a page does when clicked is not judged here.

## The tools

`scripts/page_judge/`: `hook.patch` (the judging build's one hook: the weights from `globalThis.__judgeWeights`, the
full search on the main thread with no remembered layout; applied in a scratch worktree, never committed), `many.ts`
(one captured page solved under many weight vectors, in node), `gen.py` (the variants and their screenshots),
`serve.py` and `index.html` (the judging page and its server, stdlib only), `judge_model.py` and `fit.py` (the model,
the pair selection, the fit and its report).
