# Proposal: M5, memory (three terms)

Status: `m5.chunks` **component-validated** (its form passed its gate on held-out data; not admitted: that is the
owner's decision); `m5.relearn` **proposed** (its gate was run and **failed**: numbers below); `m5.split`
**proposed** (declared from the literature, no data to validate it on). All three are computed and explained on
every solved page, weight zero. Module M5 of the reader model (the layout research's ARCHITECTURE §4.3 M5,
memory.md). Code: `ergostat/web/ui/src/lib/layout/readers/m5-memory.ts`, parameters in `readers/m5-params.json`.
The offline fitting and validation scripts are in the m5-memory work folder (`fit/`), not in the repository; the
data they read is never committed.

## The principle

Reading a page uses three memories, and a layout spends each differently:

- **Working memory, seconds.** What must be carried across a look (a filter in force set in another panel, a legend's
  series, a scale) is held in about four chunks (Cowan 2001). Past that, something is lost and the answer is read
  wrong. Distance is the lever: what is beside its use is read, not held; what is apart costs look-backs (split
  attention, spatial contiguity).
- **Place memory, days to weeks.** A reader learns where things are over repeated visits, mostly without knowing it
  (contextual cueing, Chun & Jiang 1998), and then goes to them instead of searching. Moving a panel among its
  neighbours loses what was learnt of it; scaling the whole layout does not (Scarr et al. 2013).

So a page is better when no question asks more than about four things held at once, when what is read together is
together, and when what the reader has learnt the place of stays where it was unless moving it gains more than the
looks it costs to find it again.

General, not about any page: the terms read only the page's questions, its links (writer, readers, names), each
form's chunks and legend, the geometry, the remembered layout and the trace of sightings. None names a panel kind, a
page or a project.

## The terms

| id | currency | level | what it counts |
|---|---|---|---|
| `m5.chunks` | E (per question) | page | D = the names in force on the question's panel down its chain of writers (a writer within 2° of the reader's head is read, not held) + its own mappings (legend series, panes: 1 + 0.25 (m − 1) when the legend is within 5° of its marks); p = max(0, 1 − K / D), K = 4 |
| `m5.split` | F (per question) | page | for each filter narrowing the question's panel, and its legend apart from its marks: 0 within 2°, linear to one look-back by 10°, +1 across the fold, +0.5 past an unrelated panel; two fixations a look-back |
| `m5.relearn` | F (per question) | page | R: the extra looks over the next H = 10 visits to re-find the question's panel because it moved since this viewer last saw the page, from its trace of sightings |

**m5.relearn in full.** A panel's place is known with P_loc = logistic((B − τ)/s), B = ln Σ lag^−0.5 over its sightings
(lags in visits; ACT-R base-level learning, Anderson & Schooler 1991). It is moved (1) when its reading order among the
panels both layouts show flips (Misue's orthogonal order: a wrap that keeps the order is not a flip), half moved when
only its row-neighbours change (same band), a tenth when only its form changes at the same place, and not at all when
only spans change (scaling). Steps to re-find on a visit: P × 1 + (1 − P) × (its reading rank + 1) (Cockburn et al.
2007's mixture of retrieval and search). R = moved × Σ over the next H visits (steps if moved, the new trace
starting empty, − steps if kept, the old trace growing). It is what the architecture's stability gate (§5.2 step 4)
weighs a new layout's gain against, in the same fixation currency. A panel never seen moves free.

**Inputs added (facts, not rules).** `Page.trace` (description.ts): each panel's sightings, in visits ago. Nothing
fills it yet; it is meant to be a materialization folded from `panel.seen` (weight 0.3) and `panel.used` (weight 1) events
(ARCHITECTURE §7, the owner's decision 7). Without it, a panel the remembered layout showed counts as one sighting a
visit ago, so today R is small everywhere: the term is honest about knowing little.

**What it replaces once admitted.** `m5.chunks` replaces the placeholder `load` (a per-screen chunk count: twelve
independent tiles are not a load of twelve; per question they are one each). `m5.split` replaces `placement` (its
distance part, measured in degrees). `m5.relearn` replaces `stability` (a flat 2 per row change, 1 per span ...,
whatever the reader learnt: a panel never looked at costs as much as one used daily, and scaling costs as much as a
reflow).

## Why the existing terms cannot express it

The placeholders count moves and chunks without the reader: `stability` charges a span change (a rescale, which keeps
place memory) and charges a panel never seen; `load` sums chunks over the first screen, not over what one question
asks at once; `placement` counts panels between a filter and its readers, not the distance a look has to travel. None
has a unit the other terms share.

## Evidence

All numbers are held out (never fitted on). RMSE / MSE are of the cueing effect (log RT new − old, by visit); lower is
better.

**The trace (S-1), shippable fit.** τ = 1.885 (with the search share g = 0.086) fitted on *Speed of contextual cuing*
Exp 1b (OSF h38a9, **CC BY 4.0**, 19 subjects, 12 visits); s = 0.5 chosen on that set's subject halves (0.25–0.75
were within 0.0003 RMSE: s is barely identified); d = 0.5 declared. P_loc after 1, 5, 20 daily visits: 0.02, 0.19,
0.57; after 20 daily visits and then 5, 20 or 100 visits away from it: 0.42, 0.24, 0.08.

| held out on | model (τ, s transferred; g refit, 1 parameter) | constant (exposure-blind, 1 parameter) | log-linear in exposures (2) | noise floor |
|---|---|---|---|---|
| contextual-cuing multiverse, 2 experiments, 200 subjects (research only), group curve RMSE | **0.0214** | 0.0422 | 0.0205 | 0.0195 |
| Conci & Zhao 2025 E1 letters (research only) | **0.0586** | 0.0711 | 0.0622 | 0.0573 |
| Conci & Zhao E1 scenes | **0.0605** | 0.0692 | 0.0617 | 0.0567 |
| Conci & Zhao E2 letters | 0.0603 | **0.0601** | 0.0616 | 0.0535 |
| Conci & Zhao E2 scenes | **0.0641** | 0.0719 | 0.0629 | 0.0572 |

**The gate (`gate.py`, per subject, paired) fails for `m5.relearn`:** on the CC BY set, leave-one-subject-out,
per-subject MSE 0.00808 vs the constant's 0.00826, gain 0.00018 ± 0.00016 (1.1 SE, the rule is 2); transfers pass
on 4 of 5 (multiverse 0.0380 vs 0.0393, gain 5.7 SE) and fail on Conci E2 letters (a condition that learnt nothing:
the zero line fits it best). The CC BY set is too small (19 subjects) to clear 2 SE at the per-subject level; the
group-level transfer to 200 subjects halves the constant's error. Stays **proposed**.

**A move's cost (S-2/S-3), research only.** Conci & Zhao 2025 (OSF nf2mg) moved the target in learnt contexts.
In E2, a moved display was 6–10% slower than a never-seen one for the first visits (the old place pulls the eye),
and recovered over 18 visits. With m (the share of a search wasted at the old place) the trace predicts it: E1 → E2
cross-experiment RMSE 0.051 vs 0.067 (reset, m = 0) vs 0.073 (constant cost); within E2 0.053 vs 0.070 vs 0.053
(letters), 0.073 vs 0.089 vs 0.082 (scenes); but in E1 (which showed no pull) the reset fits better (0.052 vs 0.056).
m fitted 0.06–0.20. **m is shipped as 0** until the owner decides on research-only parameters (ARCHITECTURE §9), so
R today counts only the learnt place that is lost, not the pull of the old one.

**WM-1's form (`m5.chunks`), research only, nothing fitted ships.** Xu, Adam, Fang & Vogel 2018 change detection
(OSF g7txf, 135 subjects, set sizes 4, 6, 8): K from two set sizes predicts the third with the slot form
0.5 + 0.5 min(1, K/N): |error| 0.030 vs 0.081 for linear in N (2 parameters), gain 0.051 ± 0.006 (8.6 SE); transfer
to E2 (other sessions) 0.017 vs 0.065. Interpolation (4, 8 → 6) RMSE 0.041 vs 0.051, noise floor 0.034. K there is
2.0–2.3 for coloured squares; the term keeps Cowan's K = 4 for meaningful chunks (declared). The gate passed:
**component-validated**. What it did not test: that a dashboard's legends and narrowings are chunks of that kind.
That needs the owner's look-backs (re-hovering a legend, re-opening a filter within one question).

**m5.split** has no public data on pages. Its direction is the contiguity meta-analyses (Ginns 2006; Schroeder &
Cenkci 2018, g = 0.63) on instruction, not dashboards; its 2° / 10° are eye-movement anatomy, not fits.

## Budget

Measured in node on chirp's solved Overview (21 panels, warm input, 20 sightings each): `m5.chunks` 2.9 µs,
`m5.split` 0.4 µs, `m5.relearn` 28 µs; on the solver tests' synthetic pages all under 15 µs except `m5.relearn`
(under 200 µs, the page-level budget, asserted by the test). Page level: they run on the K best, never in the row
breaker.

## What it would make worse

- **Stability can freeze a bad page.** Once admitted, R makes a learnt layout hard to leave. That is the point (Todi et
  al. 2021: adapt only when the gain beats the cost), but a layout the owner learnt by habit may block a better one;
  the gate still lets any infeasible layout change, and R decays as the trace ages.
- **The trace is a proxy.** "In the viewport for a second" is not "looked at" (memory.md §4.2 failure); a panel always
  in view but ignored would be over-protected.
- **Chunks can be bought with clutter**: putting every filter beside its reader crowds the page. M7's comfort and
  M3's grouping weigh against it.
- **Search cost is rank + 1**: a panel low on a long page costs much to re-find once lost. That rewards keeping
  learnt lower panels in place more than upper ones, which is the published shape (search grows with what is
  passed), but its scale is unfitted for pages.

## What is left

The `panel.seen` / `panel.used` events and the trace materialization (the owner's decision 7); WM-2 (relational arity)
and R-1/R-2 (gist retention, confusability) from memory.md, not built; the integration graph's other edges (shared
axes, question pairs) for `m5.split`; m (the old place's pull) awaits the owner's decision on research-only data; the
real gate is the owner's own counts: look-backs, wrong-place scrolls after a forced move, re-find steps.
