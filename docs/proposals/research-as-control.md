# Research as a control system

Working notes, 2026-12-15. Follows [research-system.md](research-system.md) (a dataset held to goals on its quality)
and [requests-as-questions.md](requests-as-questions.md) (the four verdicts). The ACH workbench in
[examples/crab-kb](../../examples/crab-kb/README.md) is the starting point: there a person finds the evidence and rates
it, and the control system ranks the hypotheses and says which cell to fill next. Here the system goes out for the
evidence itself.

## The idea in one paragraph

A research question is a stock of uncertainty. What is measured, per question, is the **margin**: how far the leading
answer is ahead of the runner-up, counted the ACH way (Heuer's Analysis of Competing Hypotheses: by inconsistent
evidence, not supporting evidence). The setpoint is the margin you need before you would act on the answer. While a
question is under its setpoint, the controller picks the **lead** (a lookup it could make next) most likely to
separate the top two answers, a valve makes it (one fetch, one read), the ranking updates, and so on, until the
question reaches a verdict. Across many questions, the share answered is held against a world that keeps changing:
new papers, new code, people moving. That is the outer loop, and it is what "kept up to date" means.

```mermaid
flowchart LR
  Q[question<br/>open] -->|leads proposed| L[(leads<br/>wanted)]
  L -->|fetch: one lookup| D[(documents<br/>fetched)]
  D -->|read: one document<br/>against the hypotheses| C[(cells<br/>rated)]
  C -->|rank| M{margin<br/>vs setpoint}
  M -->|under, leads left| L
  M -->|at or over| A[answered]
  M -->|under, no leads,<br/>two close| X[contested]
  M -->|no evidence at all| N[absent]
  H[source health] -.->|0| B[blocked]
```

## The parts

| Part | Materialization | What one item is | Who makes it (rung) |
|---|---|---|---|
| Question | `question` | the question, its setpoint, its verdict | the owner (declared) |
| Hypothesis | `hypothesis` | one competing answer, the unlikely ones included; its inconsistency and rank | the owner, or an AI proposer (inferred, marked so) |
| Lead | `lead` | one lookup the system could make: a search, a document, a measurement; its expected value | a rule from the hypotheses' terms, or an AI proposer |
| Document | `document` | one thing fetched (a paper's abstract, a module's call sites, a commit) | a program (fetch) |
| Cell | `cell` | one document rated against one hypothesis: CC, C, N, I, II, NA | a program where the rating is mechanical, a narrow AI reader where it is not |

The four verdicts of a question are states, not labels a person sets:

- **answered**: the margin is at the setpoint or over it, and no lead left could change the leader;
- **contested**: under the setpoint, no lead worth making, and two hypotheses within the margin: it goes to the owner;
- **absent**: researched, and no document bore on any hypothesis;
- **blocked**: a source the next lead needs is down or rate-limited; it waits, spending no attempts.

## The loops

| Loop | Measures | Holds | Acts |
|---|---|---|---|
| Settle | questions under their setpoint with leads left | 0 | fetch then read the lead of highest value |
| Lead supply | questions under their setpoint with no lead wanted | 0 | propose leads (a search per hypothesis, the references of a diagnostic document, an AI proposer) |
| Reader calibration | cells a second reader disagrees with, sampled | ≤ 10% | `adapt:` the share sent to a second reader; low agreement retires an AI reader's cell kind to a person |
| Freshness | answered questions whose evidence is older than its half-life | 0 | reopen: the leads to look for newer documents |
| Budget | what the AI readers spent this day | under the cap | the readers take nothing new past it (a fault: blocked, not failed) |

## The value of a lead

The controller ranks leads by what they might change, not by how much they might add:

- only the leader can lose its place, so a lead is worth most when a document it finds could be inconsistent with the
  leader (its search names the leader's terms against the runner-up's);
- value = diagnosticity it is likely to have × the source's credibility ÷ (margin + 0.5) ÷ its cost (an AI read
  costs more than a program's);
- a lead whose best outcome could not change the leader is dropped, as crab-kb drops a gap that cannot.

Value of information is the textbook name for this. For one question, choosing the next lookup is sequential
decision-making rather than feedback; the control system's own work is the aggregate: many questions, finite sources
(rate limits, an AI budget), and a quality setpoint held over time.

## Programs stay tiny

Every program does one thing to one item and prints events: list a search's results, fetch one document, measure one
module, rate one document against one question's hypotheses. None loops over items, retries, sleeps, or decides what
comes next. Every HTTP request goes through one cached `fetch`. The deciding (which lead, when, when to stop, what a
verdict is) lives in the model: folds, rules, SQL sensors, goals, `adapt:`.

## Three domains

### Papers (arXiv)

Questions whose answers are in the literature, with competing hypotheses:

- Does chain-of-thought prompting help small models (under ~10B parameters) on math word problems? (helps; helps only
  past a size; does not help; hurts)
- Which way of extending a transformer's context past its training length holds up best: RoPE interpolation or
  scaling, ALiBi, no positional encoding, or retrieval?
- Does grokking need weight decay? (needs it; any regularization does; none needed, only long training)
- Do Kolmogorov–Arnold networks beat MLPs at equal parameters? (generally; only on symbolic or smooth functions; no)
- Is the benefit of mixture-of-experts mostly from more parameters at the same compute, or from specialization?

Leads are arXiv searches built from each hypothesis's terms; documents are abstracts (the arXiv API, one request
each three seconds, cached); a cell is a narrow AI reader (a small model, no tools, one abstract and the hypotheses
in, CC to II out with a quote) or nothing when the abstract does not bear on the question.

### Code (where to split a module)

Question: where should a large package be split in two, so the parts depend on each other least? Hypotheses are
candidate splits; documents are modules, read by a program (its imports and the call sites to other modules); a cell
is mechanical: a module whose calls mostly stay on its side is consistent with a split, one whose calls cross it is
inconsistent. Leads are the modules not read yet, most central first. The margin is between the best split and the
runner-up, counted in crossing calls; it settles before every module is read, and that is the point: the loop says
when you have read enough.

### People and teams (examples/k8s-teams, reworked)

Per person, the hypotheses are the candidate teams and "on none"; documents are the KEPs they wrote or reviewed, their
pull requests' areas, their labels, and (at a company) on-call schedules; a cell is mechanical. The evidence kinds'
weights are measured against the held-out team lists (their diagnosticity) rather than chosen. Evidence expires (a
half-life), so a person who moved teams drifts back under the setpoint and is researched again.

## What to look at when it runs

- each question's margin over time, and its verdict;
- the leads made, their value, and whether the value predicted what they changed (a residual: a lead valued high that
  changed nothing says the value is wrong);
- what the readers cost, and how often a second reader agrees;
- a question's page: the matrix, the documents behind each cell, and the lead that found each document.
