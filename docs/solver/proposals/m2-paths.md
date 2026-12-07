# Proposal: M2 eye paths (m2.ttff, m2.reach, m2.order)

Status: **all three proposed**. m2.ttff and m2.reach passed their held-out gate on UEyes. UEyes' stimuli are single
screenshots, each seen whole on one screen, so the gate covers one screen only. They were moved back from
`component-validated` to `proposed` on 2026-12-06. The owner caught the explain overlay numbering a gaze stop 1 on a
panel that crossed below the fold, which no reader could look at first without scrolling. Their status files now say
`scope: {screens: "one"}`, and the gate (`ergostat/layout/gate.py`) does not promote such a term again unless a gate
on multi-screen data writes its own scope. All three are computed and explained on every solved page, and none votes
until the owner admits it. Status files:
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
- It was fitted on one screen of free viewing by strangers, at 60 Hz. Since 2026-12-06 it is applied only within one
  screen (*The viewport*, below). Before that, a panel below the fold was reached by extrapolating the fitted fall-off
  with `y / fold`, as if the whole page were on one screen. No reader sees a page that way.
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

## The viewport (2026-12-06)

**Why.** No reader sees a page taller than the window the way UEyes' participants saw its screenshots, whole, on one
screen. The page opens at its top, and the reader can look only at what is in the window. What lies below the fold is
seen only if the reader chooses to scroll, and how far they scroll is uncertain. Before this change the chain ran over
the whole page as one screen, so a panel below the fold could be the likeliest first fixation. The explain overlay
then drew it as gaze stop 1.

**What changed.**

- `readers/viewport.ts`: the geometry of the first screen. A box is wholly on it, partly on it (it crosses the fold,
  and only its visible part can be looked at), or below it. A panel can be looked at once 48 px of it is in view (or
  all of it, if it is shorter). The first screen is the window's real height, less where the page starts. Both the
  page solver (`DashboardView`, `SliceView`: `firstScreenOf`, no longer `min(innerHeight, 900) − 120`) and the explain
  overlay (measured at the opening scroll) use it.
- The scroll-depth model, also in `viewport.ts`, with its parameters in `viewport-params.json`. D(t) is the deepest
  scroll by t seconds after the page shows, in viewport heights. A reader who scrolls at all (1 − q0) starts at
  S ~ Exp(mean τ) and then goes down at a rate r ~ Exp(mean ρ) screens a second:

  ```
  P(D(t) ≥ d) = (1 − q0) ∫₀ᵗ e^(−s/τ)/τ · e^(−d / (ρ (t − s))) ds        τ = 11.1 s, ρ = 0.125 screens/s, q0 = 0.10
  ```

- `m2-paths.ts` `viewportOf(g)`: the chain is run only within one screen, the setting it was fitted in. The first
  screen's chain is built over the first screen's panels, each clipped to its visible part. That screen gets
  `B0 = UEyes' 2.66 fixations a second × (the glance less the time the reader has scrolled half a screen or more)`
  fixations, capped at B = 15. A panel below the fold is looked at with probability `P(in view within the glance) ×
  reach(chain over the screen it is seen on, the fixations it is in view for)`. The glance is B = 15 fixations at
  UEyes' rate, 5.6 s.
  - **m2.ttff** is the chain over the first screen. A question with no answer on the first screen spends the whole
    budget, B.
  - **m2.reach** is `(1 − reach over the first screen's answers) × Π over answers below the fold of (1 − P(looked at))`.
  - **m2.order**: on the first screen, the chain decides. If one panel is on it and the other below, the one on it is
    seen first. If both are below, it is not modelled and counts as even.
- `m1-attention.ts`: a part below the fold is weighted by the chance it is in view within d seconds. This replaced the
  declared fold factor of 0.3.
- The explain overlay draws the fold and numbers only what is on the first screen. A panel below the fold says
  "seen only after scrolling" with its chance of coming into view within the glance. The overlay also says the models'
  status and their one-screen limit.

**Data and sources.**

| source | what it gives | licence | used for |
|---|---|---|---|
| GazeMining (R. Menges, Zenodo 5031618, v1.0.2, 2021): 4 participants × 12 websites, Tobii 4C at 90 Hz, viewport 1024×768 | scroll events and gaze, per session | public domain (Zenodo `other-pd`; the consent form says the data are published "under the public domain license") | the fit (τ, ρ) and its check |
| T. Fessenden, "Scrolling and Attention", Nielsen Norman Group, 2018-04-15: 120 participants, over 130,000 fixations, 1920×1080 | 57% of viewing time above the fold, 74% in the first two screenfuls, 81% in the first three | copyrighted article; numbers quoted, nothing redistributed | a check of the shape (a whole visit) |
| J. Nielsen, "Scrolling and Attention", NN/g, 2010 (as quoted in the 2018 article), 1024×768 | 80% of viewing time above the fold | as above | the same |
| J. Schwartz (Chartbeat) in F. Manjoo, "You Won't Finish This Article", Slate, 2013-06-06 | across sites 10% of readers never scroll (Slate 5%); most reach about pixel 1,000 of a ~2,000 px article; 25% pass pixel 1,600 | article; numbers quoted | q0 = 0.10, declared |
| Google, "The Importance of Being Seen", 2014 (from secondary coverage: WARC, The Drum) | median viewability 68% above the fold, 40% below (display ads) | report; numbers quoted | context only |

Every published source is about whole visits to articles, shops and search results. None is about a glance at a
dashboard. GazeMining is the only public data found with both gaze and scrolling. Its participants were told to
"explore each visited page thoroughly", so the data are an upper bound on how much an owner would scroll in a glance.

Scripts: `scripts/eyes/rzip.py` reads only the files needed from the 4.7 GB archive, using HTTP range requests.
`scripts/eyes/gm_depth.py` extracts each session's deepest scroll over time, on its first page until the first
navigation, from the first gaze sample. `scripts/eyes/fit_depth.py` does the fit and its leave-one-participant-out
check.

**Validation: proposed, not validated.** The fit is scored by the Brier score of P(D(t) ≥ d), for d ∈ {0.01, 0.25,
0.5, 1, 2} viewport heights and t ∈ {2, 4, 5.6, 7, 10, 15} s, leaving one participant out at a time. The baseline is
the one-screen assumption the eye models made before: no one scrolls.

| held out | model | baseline (no scroll) |
|---|---|---|
| p1 | 0.194 | 0.319 |
| p2 | 0.137 | 0.239 |
| p3 | 0.102 | 0.053 |
| p4 | 0.134 | 0.200 |
| all (1,435 items, 48 sessions) | **0.142** | 0.203 |

The gain is 0.061, but the four held-out participants give gains of 0.125, 0.103, −0.049 and 0.066. That is a mean of
0.061 with an SE of 0.038, under 2 SE, so it does not pass. Participant p3 hardly scrolled, and for p3 the model is
worse than assuming no scroll. Four people, told to explore web pages, are not enough to validate this, and not the
right population. The scroll terms stay **proposed**.

Fitted against observed P(D(t) ≥ d), all 48 sessions (q0 = 0 in the fit; the shipped model multiplies by 1 − q0 = 0.9):

| t | d = any | ¼ screen | ½ | 1 | 2 |
|---|---|---|---|---|---|
| 2 s | 0.14 / 0.25 | 0.03 / 0.17 | 0.01 / 0 | 0 / 0 | 0 / 0 |
| 5.6 s | 0.37 / 0.40 | 0.18 / 0.33 | 0.10 / 0.21 | 0.04 / 0.02 | 0.01 / 0 |
| 15 s | 0.73 / 0.66 | 0.55 / 0.51 | 0.43 / 0.38 | 0.28 / 0.17 | 0.13 / 0.04 |

Early on, the model under-predicts short scrolls. By 15 s it over-predicts deep ones. In GazeMining's first 5.6 s,
89.5% of gaze samples fell on the page's first screenful and 8.5% on the second. Over the first 15 s it was 82%, 15%
and 3%, close to NN/g 2010's 80% above the fold. Over the whole first page (a median of 69 s) it was 44%, 23%, 13% and
9%, flatter than NN/g 2018's 57%, 17% and 7%, as an explore instruction would make it.

The within-screen parts (the chain, the prior) keep their one-screen gates. They are valid where they are now
applied, within a screen. The composition (first screen, scroll, then the chain on a later screen) has no data to
check it against. Its terms are proposed.

**Facts for the constraint solver.** The reader models become facts that feed constraints, such as "the purpose
question's answer is on the first screen". The facts below are per panel per placement, from `viewportOf(geometry)`
(`m2-paths.ts`, type `PanelView`). The geometry is the candidate placement at the page's width and its first-screen
height (`page.fold` = `firstScreenOf`: the real window, less where the page starts).

| fact | type | meaning | kind | status |
|---|---|---|---|---|
| `on` | `"full" \| "part" \| "below"` | wholly on the first screen; crossing the fold (only its visible part can be looked at); or below it | geometry, exact | defined |
| `frac` | 0..1 | its share on the first screen | geometry, exact | defined |
| `need` | ≥ 0 viewport heights | the scroll before 48 px of it (or all of it) is in view; 0 means it can be looked at before any scroll | geometry, exact | defined |
| `pInView` | 0..1 | P(in view within the glance, 5.6 s) = `P(D(5.6) ≥ need)`; 1 when `need = 0` | the scroll model | proposed (GazeMining, check not passed) |
| `pLooked` | 0..1 | P(looked at within the glance) = `pInView × reach(the chain on its screen, the fixations it gets)` | chain (one-screen gate) × scroll model | proposed |
| `fixations` | 1..15 | the fixations the screen it is seen on gets in the glance | derived | proposed |

How a constraint should read them:

- Make hard or exact constraints only from the geometry facts (`on`, `frac`, `need`). They are not models. For example,
  "the purpose question's answer is on the first screen" is `on = "full"` (or `on ≠ "below"` and `frac ≥ x`) for one of
  its answering panels. "Nothing important is cut by the fold" is `on ≠ "part"`, or `frac ≥ 0.5`.
- Use the probabilities (`pInView`, `pLooked`) only as soft preferences or explanation while they are proposed. For
  example, "P(the purpose answer is looked at within the glance) ≥ 0.9" needs the answer on the first screen anyway:
  below it, `pInView` is under 0.4 at any depth.
- Each fact is per placement. Moving a panel changes its own `on`, `need` and `pInView` and nothing else's, so they can
  be precomputed per (panel, y, height) without the rest of the page. `pLooked` depends on its screen's other panels,
  through the chain.

## Elements (2026-12-06)

**Why.** The owner: "The eye tracking seems to only look at entire panels. It should look inside the panels. Our
current code usually only shows 2 panels above the fold, so using a panel-level eye tracking only tells us which of
the two panels we think a user will look at first." The eye models now run over each panel's elements.

**What.** `lib/layout/readers/eyes-elements.ts` `elementEyes(elements, W, F)`:
- The input is each panel's elements (`lib/layout/elements`: role, box, font, weight, contrast, hue, answer, rank),
  measured from the drawn page today (`measurePage`) and predicted before drawing when `predict.ts` lands. Containers
  (a row, a tile, a pane) are not states: the eye lands on what they hold. A thin mark (a line, an edge, a tick) is
  read as the ink it draws, a square of its length times its stroke about its centre, never its bounding box.
- **M1 over elements**: each first-screen element's share of the first 3 s is the fitted UEyes prior's mass over the
  element and a margin of half a degree (24 px), times exp(the fitted content utility of what it is: words, a
  number, a mark; its line height; its hue). The rest is the background. The margin is an assumption: fixations land
  within about a degree of their target (AOI margins, Orquin, Ashby & Clarke 2016), and M1 was fitted on unpadded
  parts.
- **M2 over elements**: the fitted gaze chain with the elements as states, in the page's reading order (panels
  row-major, then each component's own order, `rankElements`), run only within a screen (`viewportOf`: the first
  screen, then each screen scrolled to, with the scroll model above). Its first landing is M1's shares: the chain's
  own start knows only size and place, and M1 also knows what an element is. The moves after that are the chain's.
- **Per panel**: its answer elements (`markAnswers`: a stat's number, a chart's latest value and labelled peaks,
  anything red or amber; a question's own answer is the caller's to set). `looks` is the expected fixations before the
  first lands on one, within B = 15 (B when none is on the first screen). `seen` is P(one is looked at within the
  glance), scrolling included. These are the constants the constraint model reads (MODEL.md §1.6).
- **The overlay** shades each first-screen element by its share and numbers the likeliest path over the first
  screen's elements. Each panel's callout says its answer element's looks and `seen`, and the summary says these
  numbers are not validated at element level.

**Validation at element level (2026-12-06, `scripts/eyes/element_eval.py`).** The data come from the loaders in
`scripts/eye_elements.py`. They sit outside the repository and nothing from them is committed:

- **UEyes** (CC BY 4.0): 990 images. Text lines and faces are segmented; graphics are not, so 45% of fixations land on
  no element.
- **MASSVIS** (research and education only): 393 charts with hand-drawn element polygons. It is used to check only,
  never to fit.

The split holds out 30% of the images and 30% of the viewers, by a hash of their ids. On MASSVIS, every image is
scored with its held-out viewers. Each element's mean first-visit index over the held-out viewers is compared with
the predicted order by Kendall τ-b, per image. Reach is the Brier score of P(fixated within B = 15), per held-out
viewer and element. "Δτ" is the element model's τ less the other's, paired per image, ± SE.

| UEyes, held out (276 images) | τ first-visit order | Δτ | Brier, reached within 15 |
|---|---|---|---|
| **element model** (M1 start, M2 chain, background state) | **0.337 ± 0.012** | | **0.0953** |
| salience + reading order | 0.173 ± 0.016 | +0.164 ± 0.017 | 0.0952 |
| the panel split by area | 0.275 ± 0.012 | +0.062 ± 0.011 | 0.1123 |
| M1 alone | 0.333 ± 0.012 | +0.004 ± 0.002 | 0.0981 |
| M2 chain alone (its own start) | 0.335 ± 0.011 | +0.001 ± 0.005 | 0.1062 |
| element model, no background state | 0.340 ± 0.011 | −0.003 ± 0.004 | 0.1060 |
| element model, M2 refitted on UEyes elements | 0.334 ± 0.012 | +0.003 ± 0.001 | 0.0958 |

| MASSVIS, check only (393 charts) | τ | Δτ | Brier |
|---|---|---|---|
| **element model** | **0.511 ± 0.008** | | **0.121** |
| salience + reading order (its logistic fitted on UEyes) | 0.296 ± 0.012 | +0.215 ± 0.012 | 0.194 |
| the panel split by area | 0.380 ± 0.009 | +0.132 ± 0.006 | 0.150 |
| M1 alone | 0.511 ± 0.009 | +0.001 ± 0.006 | 0.131 |
| M2 chain alone | 0.493 ± 0.008 | +0.018 ± 0.004 | 0.122 |
| element model, M2 refitted on UEyes elements | 0.517 ± 0.008 | −0.006 ± 0.003 | 0.121 |

What this says, plainly:

- **Order: the element model beats both named baselines by a wide margin**, on UEyes held out and on MASSVIS. It beats
  salience plus reading order by 0.16 to 0.21 in τ and the panel split by area by 0.06 to 0.13, all well over 2 SE.
  Almost all of that comes from M1: M1 alone orders elements about as well. The chain adds little to the order: on
  UEyes, +0.004 over M1 alone (2 SE) and +0.001 over the chain alone (not significant).
- **Reach within the glance: a tie with salience plus reading order on UEyes** (0.0953 against 0.0952). That baseline
  is a logistic fitted on UEyes' own training split. The element model does not beat it there. Adding the background
  state was needed to get even that: without it the chain over-predicts reach (0.106). On MASSVIS the element model is
  far better (0.121 against 0.194), but there the logistic is used out of its domain.
- **The element-level refit of M2 did not help** on held-out data: Δτ +0.003 on UEyes and −0.006 on MASSVIS, and the
  Brier score is no better. So the panel-level UEyes parameters are kept, and the refitted ones are not shipped (they
  are recorded in the script's output only).
- Every image in both sets is one screen. None of this checks the composition with scrolling (*The viewport*), which
  stays proposed.

Status: the element order (`looks`) passes its gate against both baselines and is validated within one screen. The
element reach (`seen`) ties its best baseline and is not validated. Both are said so wherever they are shown. They
were not added as new registry terms: the constraint model reads them as constants (MODEL.md §1.6), from **predicted**
elements (`elementConstants(geometry, facts)`, also in the solve trace's `eyes.elements`), so a rendering never drawn
can be priced. A panel with no marked answer element (a table, or a chart drawn without its latest value) is answered
by what it shows, all its elements except the title and note, and is marked `by: "content"`.
