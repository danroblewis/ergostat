# Proposal: M2 eye paths (m2.ttff, m2.reach, m2.order)

Status: **m2.ttff component-validated, m2.reach component-validated, m2.order proposed**. All three are computed and
explained on every solved page, and none votes until the owner admits it. Status files:
`ergostat/web/ui/src/lib/layout/status/m2.{ttff,reach,order}.json`. Code: `lib/layout/readers/m2-paths.ts`. Fitted
numbers: `lib/layout/readers/m2-params.json`. Tests: `tests/test_layout_m2_paths.py`.

**Principle.** The eye moves over a page panel by panel. Where it goes next depends on the page, not on the person:
nearer panels, bigger ones, the next one in reading order, ones that line up, the top and the left. It also tends to
stay where it is. A chain over the panels captures this, and from the chain three things follow: how many looks it
takes to reach a question's answer, whether the answer is reached within a glance at all, and whether a filter is seen
before what it narrows. This is general reader psychology. It is fitted on strangers looking at screens and is never a
rule for a particular page.

**Why the existing terms can't say it.** The placeholder `placement` counts the panels between a filter and its
readers, and `position` scores slots by a guessed top-left weight. Neither knows that a big panel two rows down can be
reached sooner than a thin one beside the first, or that a reader directly under its filter is likely seen first
anyway. M4's reading order is the order the boxes give. It is not the order the eye takes, and the two differ: on
held-out data the eye's first-visit order agrees with the reading order at τ = 0.29, and with this chain at τ = 0.52.
M1 (attention density) says how much looking each panel gets, but not in what order.

**Formula.** A conditional logit (McFadden 1974) for the next panel j, given the current panel i:

```
u(i→j) = 0.600·log(area_j / page) − 0.102·dist°(i,j) + 0.017·right + 0.063·down + 0.698·[j next in reading order]
         + 0.338·[j previous] + 0.253·[i, j share a row or column] + 1.217·[i = j] − 0.457·x_j/W − 1.093·y_j/fold
P[i][j] = softmax_j u(i→j)
p0[j]   = softmax_j (0.775·log area_j − 0.970·x_j/W − 1.250·y_j/fold − 0.007·[first] − 0.121·°from centre)
```

The weights are maximum likelihood on UEyes. From P, by absorbing-chain algebra (Kemeny & Snell 1960):

- **m2.ttff** (F, page): for each question, the expected fixations before the first fixation on any of its answering
  panels, counted within the glance budget: `E[min(T, B)] = Σ_{n<B} P(T > n)`, the start vector propagated with those
  panels absorbing (the quantity checked calibrated on UEyes: 11.5 predicted, 11.5 observed). A question with no
  answering panel on the grid counts as B. (First written as the untruncated `π0ᵀ (I − Q)⁻¹ 1` capped at 4B; changed
  at integration, 2026-12-06: under currency scoring that made a panel far down cost up to 4B to find while a missing
  one cost B, so the search folded answers to save looking. The gate's order statistic was already this truncated
  form, E[min(T, 15)] (`first_visit` in the fit's m2lib.py), so the shipped term is the one the gate tested; `ttff`
  keeps the untruncated form for the tests only.)
- **m2.reach** (E, page): for each question, `1 − P(one of its panels is fixated within B = 15 fixations)`, found by
  propagating the start vector B − 1 steps with the targets absorbing. B is the low end of the owner's 15–30, the end
  UEyes can check. A question with no answering panel counts as 1.
- **m2.order** (E, page): for each question, the chance that the eye reaches an answering panel before the filter that
  narrows it, with both absorbing. Filters combine as a noisy-OR. It `replaces` the placeholder `placement` once
  admitted.

A panel with no area (folded, empty) is not a state of the chain. The chain is built once per candidate and memoised
on its geometry, so the three terms cost one build.

**Evidence.** Fitted on UEyes (Jiang et al., CHI 2023; CC BY 4.0, zenodo.org/record/8010312): the web and desktop
screenshots, raw GP3 fixation logs, and AOIs taken from a recursive XY-cut of each screenshot (gutters and full-span
colour edges). The split is 70/30 by image (`gate.split`, seed `m2.paths`): 531 training images with 83,762
transitions, 246 test images with 39,384 transitions. The transfer set is WebSaliency (Chakraborty et al. 2022; 450
web pages at 1280×720, EyeLink 1000). It is research-only data, used to validate and never to fit, and nothing from it
is committed.

| held out | M2 chain | baseline | ceiling |
|---|---|---|---|
| log-likelihood per transition, UEyes | −1.547 nats | −1.805 (a reading-order chain: next and stay, fitted); −2.532 uniform | |
| first-visit order, Kendall τ vs one half of the viewers, UEyes (233 images) | **0.518** | 0.292 (the reading order) | 0.632 (split-half human) |
| same, WebSaliency transfer (356 images) | **0.498** | 0.369 | 0.744 |
| Brier, reached within 15 fixations, UEyes (238 images) | **0.173** | 0.220 (a logistic in reading rank and page size) | |
| same, WebSaliency transfer (367 images) | **0.162** | 0.210 | |

- On UEyes, m2.ttff's τ gain is 0.225 ± 0.021 (bootstrap SE), and it covers 66% of the distance from the baseline to
  the ceiling. On WebSaliency it covers 34%.
- On UEyes, m2.reach's Brier gain is 0.047 ± 0.003, and 0.048 ± 0.004 on WebSaliency.
- Calibration on UEyes is close. E[min(T, 15)] has a mean of 11.5 predicted against 11.5 observed, r = 0.78. In
  reach bins, 0.29 predicted is 0.28 observed and 0.91 is 0.93.
- On WebSaliency, reach is over-predicted by about 0.15, while the order still transfers. A fixation count depends on
  the tracker and on how fixations are detected (60 Hz against 1000 Hz). A budget counted in fixations inherits that.

Two variants were fitted and did not earn their cost, so they were left out:

- A history (inhibition of return) feature, simulated by Monte Carlo, changed the log-likelihood by +0.0003 nats and
  τ by −0.004.
- A three-strategy mixture fitted by EM changed the log-likelihood by +0.009 nats and τ by −0.0002.

m2.order has no gate: no public scanpath data has filters and readers. It is the same validated chain, read differently.

**What it would make worse.**
- It was fitted on one screen of free viewing by strangers, at 60 Hz. Below the fold, the chain extrapolates the
  fitted fall-off with `y / fold`. It models no scroll, which is M6's action, so a below-the-fold panel's TTFF is large
  and is meant only as a ranking.
- It rewards size, since bigger panels are found sooner. Once admitted it would pull important answers toward big,
  top-left boxes. M7 (comfort) and M3 (misread at size) are the counterweights.
- It is blind to the question and to familiarity. A returning owner's first look goes where memory says (M5 S-1), not
  where this chain says.
- The AOIs are XY-cut boxes of screenshots, not ergostat's panels. The τ against the reading order uses the same
  segmentation for both, so the comparison is fair, but the absolute numbers depend on it.
- Budget, measured in node on this Mac under heavy load (load average about 120 on 28 cores), so the numbers are
  inflated:
  - all three terms on the solver's test pages, geometry included: about 80–230 µs a call;
  - on chirp's Overview (17 panels with area): 230 µs for the chain and about 630 µs for all three terms with 12
    questions;
  - a 24-panel page: about 110 µs for the chain and 890 µs for TTFF plus reach to 8 targets.

  The page-level budget is 200 µs (ARCHITECTURE §4.6). The terms run once per solve on the chosen layout, not in the
  search. They have not been measured on an idle machine. A re-rank of K candidates needs one TTFF solve
  per question: O(k³).
