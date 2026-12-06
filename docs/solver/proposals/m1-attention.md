# Proposal: M1, the eye's attention density (two terms)

Status: **proposed**. Both terms passed their component gate on UEyes, but UEyes' stimuli are single screenshots each
seen whole on one screen, so that gate says nothing of a page taller than a screen. They were moved back from
`component-validated` to `proposed` on 2026-12-06 (the owner caught a gaze stop numbered 1 on a panel crossing the
fold), and their status files say `scope: {screens: "one"}`, which keeps the gate from promoting them again
(`ergostat/web/ui/src/lib/layout/status/m1.prior.json` and `m1.glance.json`). Neither votes until the owner admits it
(invariant 14). Code: `ergostat/web/ui/src/lib/layout/readers/m1-attention.ts`. Fitted parameters:
`readers/m1-params.json` (UEyes, CC BY 4.0, shippable). Tests: `tests/test_layout_m1_attention.py`. Design:
ARCHITECTURE §4.3 M1, eye-saliency.md §2, §7 and §8 (the research phase's reports).

## The principle

A glance does not go everywhere evenly. On a screen of a user interface, eyes go first and most to the top left and
just above the centre, whatever is shown (UEyes: "instead of a center bias, there is a strong top-left bias", across
UI types and durations). What is drawn changes that a little: words draw more looks than empty space, larger type
more than smaller, and colour more than grey. An answer placed where the glance seldom goes is often missed. A page is
good when the looks go where the answers are.

## The terms

| id | currency | level | what it says |
|---|---|---|---|
| m1.prior | E | row | The chance that a glance by position alone never lands on a panel, weighted by the panel's importance. Per question: its best-placed answering panel. |
| m1.glance | E | page | The same chance, with every part of the page competing for the glance: position, then what each part is (words, numbers, marks), its type size, its ink and its colour. |

Both give a probability per question (an E term: a missing answer). The glance is the owner's (5 to 15 s; the
placeholder `GLANCE` uses 22 fixations). Here it is UEyes' 7 s map and its measured 18.6 fixations. The why also
gives the first second's shares (UEyes' 1 s map) and the rank agreement (Kendall τ) between panel importance and
first-second attention. ARCHITECTURE §8 says rank agreement is the safest read-out while calibration on ergostat
pages is unknown.

The two terms are alternatives, and only one of them should be admitted. `m1.prior` is the row-local one, so the row
breaker can use it exactly. `m1.glance` holds more information but works only at page level (the parts compete).
Both list `position` (the placeholder they measure) in `replaces`.

## Why the existing terms cannot express it

The placeholder `position` guesses a slot value: `exp(−y / 1.5 fold) × (1 − 0.15 col / 12)`. That has the right sign
but no data behind it, and it treats every panel alike whatever it shows. Held out on UEyes, read as a density, it
scores 0.105 bits per fixation over uniform. The fitted prior scores 0.378 (below). No other term models where looks
go. M2 (`m2.*`) models the order of looks between panels, and its chain needs a salience per panel, which this
module supplies.

## The formulas

The prior Π_d: a mixture of 3 anisotropic Gaussians (ρ = 0). It uses Clarke & Tatler's coordinates: the origin is
at the viewport's centre and both axes are divided by half the width. There is one mixture per duration d ∈ {1, 3,
7 s}, truncated to the screen. K = 3 was chosen by held-out likelihood on a validation fold, against K = 1, 2 and 4.
A box's mass is Σ_k w_k · ½[erf]_x · ½[erf]_y. At run time this is read from per-pixel cumulative tables (the summed-area table of
eye-saliency §7.2), so it costs lookups, never an erf. The first screen sums to one. A part on a later screenful has
its mass at its place in that screenful, times the chance it is in view within d seconds at all: `P(D(d) ≥ need)`,
the scroll-depth model of `readers/viewport.ts` (see m2-paths.md, *The viewport*), where `need` is the scroll that
brings 48 px of it into view. That model is fitted on GazeMining and is proposed: its held-out check did not pass.
(Until 2026-12-06 this was a declared fold factor of 0.3 a screen, from memory and unverified. NN/g's published
shares give 0.17 / 0.57 = 0.30 for a whole visit, but a glance of 1 to 7 s scrolls far less: on GazeMining, 2% of
readers had scrolled a whole screen by 5.6 s.)

The content model, a conditional logit over the page's skeleton parts:

    u_e = log Π_d(box_e) + θ_kind + β·log(area_e / W² / 10⁻³) + δ·log(lineHeight_e / W / 0.015) + γ·ink + κ·chroma
    a_e = exp(u_e) / (Π_d(background) + Σ exp(u_e'))

- **kind:** text (title, text, label, tick, legend, row, node, control, axis), number (value, number), or graphic
  (marks).
- **ink:** a kind's median in the fitting data (text 0.81, number 0.80, graphic 0.67). The skeleton does not give
  ink yet.
- **chroma:** 0, or 0.37 for a hued part (amber, red, the accent). 0.37 is the 90th percentile of text parts in the
  fitting data. This is an assumption: ergostat's hues are warnings, and UEyes has no greyscale pages.
- **Nested parts:** a part that holds others (a stat's tile holding its number, a pane holding its plot) counts only
  the mass they leave uncovered.

Per question, p_missed = (1 − A_q)^k. A_q is the share of the best answering panel and k is the glance's fixations.
This treats fixations as independent draws, with no inhibition of return, so it overstates revisits. The M2 chain and
its Monte Carlo checker are the better model of order.

The fitted weights (7 s; ± one SE; the background is 0):

| text | number | graphic | face | β (log area) | δ (log line height) | γ (ink) | κ (chroma) |
|---|---|---|---|---|---|---|---|
| 0.73 ± 0.02 | 0.45 ± 0.03 | 0.42 ± 0.02 | 0.94 ± 0.03 | −0.034 ± 0.003 | 0.22 ± 0.01 | 0.30 ± 0.02 | 0.14 ± 0.03 |

At 1 s the content weights are smaller (text 0.24, number 0.17, graphic 0.19, δ 0.33, κ 0.28), and the prior is more
concentrated top-left. Both match UEyes' finding that the quadrant differences change with time. β ≈ 0 means that
beyond its prior mass a part's size adds nothing. That matches Leiva et al. 2020 ("element size had no significant
correlation with fixation count"). Faces are fitted but never occur on ergostat pages.

## Evidence (held out, against a baseline and a ceiling)

**Data.** UEyes desktop UIs and webpages: 990 screenshots, 62 viewers, raw Gazepoint fixations. The raw logs were
mapped to image pixels with the display's scale-to-fit; the check is CC 0.81 against the published fixation maps,
against 0.27 for native size. The split is 70/30 by image (693/297, stratified by type).

**Parts.** UEyes' release has no segmentation boxes, though ARCHITECTURE expected them. Parts are therefore made
from the pixels: Apple Vision text lines (with their string, for number against words, and their height) and faces,
plus connected regions of busy 128-column grid cells not covered by text (the graphics).

**Ceiling.** Split-half: the blurred fixations of half the viewers, mixed with the prior, predict the other half. The
mixing weight is fitted on training images.

**Cross-dataset.** FiWI (Shen & Zhao 2014: 149 webpages, 11 viewers, 5 s), never fitted on. Its licence is not
stated, so it is used for internal validation only and nothing from it ships.

Information gain is in bits per fixation over a uniform density (Kümmerer et al. 2015). The paired gain is tested
against 2 bootstrap SEs (ergostat/layout/gate.py).

| term | data | model | baseline | ceiling | gain ± SE | passed |
|---|---|---|---|---|---|---|
| m1.prior (7 s) | UEyes held out (298 images) | 0.378 | −0.140 (Clarke & Tatler's fixed centre bias) | 0.892 | 0.518 ± 0.036 | yes |
| | FiWI (transfer) | 0.385 | 0.296 | 1.216 | 0.089 ± 0.020 | yes |
| | UEyes, against the placeholder `position` | 0.378 | 0.105 | | 0.273 ± 0.011 | yes |
| m1.glance (7 s) | UEyes held out | 0.489 | 0.378 (the fitted prior alone) | 0.892 | 0.111 ± 0.008 | yes |
| | FiWI (transfer) | 0.696 | 0.385 | 1.216 | 0.311 ± 0.010 | yes |

The other metrics, UEyes held out and then FiWI:

| d | IG of content over the prior (bits/fix) | ceiling over the prior | NSS prior → model | CC prior → model | shuffled AUC prior → model |
|---|---|---|---|---|---|
| 1 s | 0.043; FiWI 0.212 | 0.173; FiWI 0.778 | 1.13 → 1.20; FiWI 1.27 → 1.61 | 0.40 → 0.42; FiWI 0.39 → 0.46 | 0.504 → 0.526; FiWI 0.497 → 0.579 |
| 3 s | 0.092; FiWI 0.290 | 0.474; FiWI 0.803 | 0.93 → 1.05; FiWI 0.88 → 1.30 | 0.39 → 0.43; FiWI 0.40 → 0.51 | 0.500 → 0.543; FiWI 0.498 → 0.590 |
| 7 s | 0.108; FiWI 0.311 | 0.543; FiWI 0.831 | 0.70 → 0.85; FiWI 0.68 → 1.09 | 0.38 → 0.44; FiWI 0.37 → 0.51 | 0.499 → 0.561; FiWI 0.503 → 0.616 |

What this shows:

- **Position carries most of what is predictable.** Over uniform, the prior alone gains 0.80 bits per fixation at 1 s
  and 0.38 at 7 s, and it grows weaker with time, as UEyes found.
- **Content adds a real but modest gain.** It is 20% of the gap between the prior and the human ceiling at 7 s, and
  25% at 1 s.
- **It transfers to FiWI** without refitting, and there it gains more than on UEyes.
- **sAUC is near 0.5 for the prior, by construction:** shuffled AUC discounts position.

The content model also holds by UI type (7 s, IG over the prior): desktop 0.136, webpage 0.080.

**Not used.** MASSVIS (part weights inside charts: title, axis, legend) is research-only. Nothing is fitted on it,
and the owner decides whether parameters from it may ship (ARCHITECTURE §10 item 9). WebSaliency was not obtained.

## What it would make worse

- **Transfer.** All the data is strangers free-viewing colourful pages for seconds. The owner is an expert who
  returns to his own greyscale pages with a question. The prior may overstate how much he looks at the top left of a
  page he knows. M5 (familiarity) has to correct this. Admission needs an ergostat-native check, such as his
  first-use order, BubbleView-style clicks, or his picks between layouts.
- **Warnings.** κ is fitted on colour in general, not on a red word. A hued part gets a modest lift (κ·0.37 ≈ 0.05 at
  7 s), so the solver is barely credited for where a warning sits, as eye-saliency §8 asks. The gap report on
  peripheral vision warns that red in thin strokes is not seen beyond 2 to 3°. That is not modelled here.
- **The fold.** Each later screen restarts with the prior's top bias, weighted by the chance it is in view. That is a
  discontinuity at the fold, and the scroll model under it was fitted on four people told to explore web pages, not
  on an owner glancing at a dashboard. It should be fitted to the owner's own scroll records.
- **Independence.** (1 − A)^k counts fixations as independent. The answer parts of a near-zero-share panel are
  reported as almost surely missed, and a panel that is not drawn (a 0×0 drawing) gets nothing.
- **Part kinds are coarse.** The kinds are text, number and graphic only. Titles are text of their size. Nothing
  distinguishes a title from a label but the line height.

## Budget (ARCHITECTURE §4.6)

Measured in node on the solver tests' synthetic pages (40 to 44 parts), the median of 5 batches, on a loaded
machine:

| term | budget | measured |
|---|---|---|
| m1.prior, row | ≤ 5 µs | 0.13 to 0.3 µs a row (cumulative tables, one per duration, width and fold) |
| m1.prior, page `eval` | ≤ 200 µs | 1.5 to 4 µs |
| m1.glance, page `eval` with a fresh input (geometry, questions, attention at 1 s and 7 s) | ≤ 200 µs | 15 to 70 µs warm; about 35 to 120 µs before part weights are memoised |

## On chirp's Overview

The page was solved at 1280 (judged at the wide band's 1150) from the scaffold's dump, at the 1 s and 7 s maps:

- **Most of the first second goes to the top left.** `glance` (the stat, importance 2.2) gets 17.6% (7 s: 15.3%),
  then the page query 6.6% and `stocks` 3.5%.
- **The diagrams get almost nothing** (dynamics 0.7%, process 0.8%, blocks 2.7%), although they sit high on the page.
  In the dump their drawings are empty (0×0 skeleton boxes: no data loaded), so only their titles draw looks. That is
  a fact about the page as dumped, not about a diagram.
- **Importance and attention agree only weakly** (τ = 0.21).
- **Missed:** a 19-fixation glance misses `runs-blocks` with 95% chance. The questions `base` and `panel:moves` have
  no shown panel and are missing for sure.

The overlays are in the scratchpad: `readers/m1-attention/overview-m1-heat-{1s,7s}.png`.
