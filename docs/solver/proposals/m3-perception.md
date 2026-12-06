# Proposal: M3 perception (m3.misread, m3.find-off, m3.grouping)

Status: **m3.misread component-validated, m3.find-off proposed, m3.grouping proposed**. m3.find-off passed its gate on
single-display search data (Wolfe, Palmer & Horowitz 2010), but a panel below the first screen is counted by a declared
rule, not by data. It was moved back to proposed on 2026-12-06 for pages taller than a screen (its status file says
`scope: {screens: "one"}`). None votes: each
is computed and explained on every solved page (the layout's `reader`), weight zero, until the owner admits it.
Status files: `ergostat/web/ui/src/lib/layout/status/m3.*.json`. Code: `lib/layout/perception.ts` (the models),
`lib/layout/readers/m3-perception.ts` (the terms), `ergostat/layout/perception.py` (the stdlib mirror, held equal by
`tests/test_layout_m3.py`). One new fact: `PanelFacts.off` / `warn`, the state words an answer holds that the page
draws red (off, stuck) or amber (open, stale, correcting) (`facts.ts offWords`).

These are three general rules of how any reader perceives any page. None names a page, a panel or a system.

## 1. m3.misread: reading a value off a chart at a size (E, row level)

**Principle.** A value read off a plot is read less precisely once the plot has fewer pixels than the precision the
question needs: no loss above a knee, a constant loss for each halving below it.

**Why the existing terms can't say it.** `hidden` counts what a smaller form leaves out (columns, series, axes), not
how well what it keeps is read. A 22 px sparkline keeps every point and still loses precision.

**Formula.** Virtual resolution `v = height × bands × (2 if mirrored)`. Knee `K = c · range / precision`, `c = 0.6`.
Error added, as a share of the range: `Δ = s · max(0, log2(K / v))`, `s = 3.5 / 200`. As a probability (currency E):
`p = P(|e| > τ; m = τ + Δ) − P(|e| > τ; m = τ)`, with half-normal errors, `τ` the precision asked (default 1/40 of the
range, Heer, Kong and Agrawala's "within 5 of 200"). A reader above the knee is assumed to miss by `τ` on average. So
`K = 24 px`, and `p ≈ 0.04` at 22 px, `0.21` at 12 px. Questions of order or direction ("which is larger", "is it
rising") lose nothing to size (HKA09: 96 to 98% at every height), so they are not counted. Row level: Σ importance × p
over the row's panels; on the page, per question (noisy-OR).

**Evidence.** Heer, Kong & Agrawala 2009 (CHI): knee 24 px, slopes 4.1 (main) and 3.5 (follow-up) units per log2 px,
R² 0.986 and 0.980. Heer & Bostock 2010 (CHI) experiment 3: 40 px charts worse, flat from 80 px on a 0 to 100 scale;
gridlines at least 8 px apart. Means digitised from HKA09 Fig. 8/9 and HB10 Fig. 11 (no raw data is public).

| test (held out) | model | baseline (size-blind) | ceiling (noise) |
|---|---|---|---|
| HKA09 follow-up, predicted with the main experiment's slope (6 conditions, mean abs. error, units) | 0.42 | 2.17 | 0.31 |
| HB10 exp. 3, never fitted (6 conditions: grids 20/50/100 × 40/80 px, units) | 0.34 | 0.78 | 0.54 |

The knee rule predicts HB10's knee at 60 px (0.6 × 100 / 1) and a 1.0 unit rise at 40 px. The observed rise is 1.19.
Gate: passes (paired gain 1.75 ± 0.47 SE; transfer gain 0.44 ± 0.19).

**A negative result, kept.** Fitting the knee freely on the digitised HKA09 means does not identify it. The fit
profile is flat from 32 to 96 px, and the free fit (K ≈ 64 px) transfers badly to HB10 (RMSE 1.73, worse than
size-blind at 0.91). So the constants are the authors' own (declared), not refitted.

**What it would make worse.** It favours taller plots and mirrored/banded forms where precise reading is asked. It
can push a time chart to the sparks form only through other terms. It does not know a page's actual precision until
pages write their questions (default 1/40). The high-DPI question is open: the papers ran on ~90 dpi screens, and
the knee may be lower in CSS px on Retina.

## 2. m3.find-off: finding the off thing (F, page level)

**Principle.** A single red mark among grey is found almost at once (pop-out), but only where its colour can be seen.
A thin red word is not seen from the periphery, so the eye must first reach its panel. Distractors that share the
target's colour (amber, being near red) slow the search.

**Why the existing terms can't say it.** `position` weights importance by place. Nothing counts the looks needed to
find what is off, or what other hues on the page cost that search.

**Formula (symbolic guided search, Duncan & Humphreys; Wolfe GS6).** A distractor of another hue is passed over with
probability `γ_colour = 0.97`. One differing only weakly (shape or orientation; amber, declared) is passed over with
`γ_orient = 0.60`, and one with no difference never is. With `C` the expected candidates left, selections are
`E[k] = (C + 2) / 2`. Fixations are `E[k] × 86 ms / 250 ms`. A thin red word (the page's off state) guides only within
2.5° (declared from the gap-peripheral report, unverified). So the eye first visits the first screen's panels in
random order, `(P − 1 + 2) / 2` fixations, then searches the panel guided. A solid red mark wider than that radius
guides from anywhere. Below the first screen, it costs every first-screen panel plus one. Value per question
(fixations, currency F).

**Evidence and gate.** Wolfe, Palmer & Horowitz 2010 (Vision Research 50:1304) RT data: feature (red among green),
conjunction (colour × orientation) and 2-among-5 search, set sizes 3/6/12/18, 113,069 correct trials, 29 observers.
Observed present/absent slopes: 1.2/−0.7, 9.2/26.1 and 43.1/95.3 ms/item. That is the published pattern (near 0,
about 10, 30 or more; absent about twice present). The three parameters come out in closed form from the present
slopes: `t = 86 ms` (70 to 105 over random halves), `γ_colour = 0.97` (0.95 to 0.99), `γ_orient = 0.60` (0.47 to
0.75).

| test (never fitted on absent trials; leave one observer out, 29 observers) | model | baseline | ceiling |
|---|---|---|---|
| abs. error of the held-out observer's target-absent slope, ms/item | 14.25 | 38.33 (no guidance) | 14.38 (other observers' own absent mean) |

Gate: passes (gain 24.1 ± 3.8 SE). The model reaches the ceiling: it predicts absent slopes as well as the absent
data of the other observers do. With random halves: 12.5 against a serial baseline of 41.3, a size-blind 57.2 and a
split-half ceiling of 13.1.

**Not validated.** The validation covers the guided-search core on lab displays. Three parts of the page mapping are
declared and unvalidated:
- the 2.5° radius for thin red words;
- the panel-level unguided visit;
- 250 ms a fixation. The fit gives about 2.9 selections a fixation, where the architecture guessed 4 to 5.

**Licence.** The Wolfe lab's page states no licence ("please tell your readers where you got it"). The status file
marks the dataset `shippable: false`. The three fitted numbers agree with the published descriptive slopes, but they
were fitted on that data, so whether they may ship is **the owner's decision**. The data are not committed.

**What it would make worse.** It rewards a page whose off item sits on a panel the eye reaches early, or in a solid
mark. It cannot see off states that the answer does not say in words (an off stretch in a chart is not in the facts
yet). Amber's weaker guidance is a declared guess.

## 3. m3.grouping: seeing groups (E, page level)

**Principle.** Panels meant to be read together are seen together:
- a filter and what it narrows;
- one figure in parts (a family);
- the panels of a titled row.

Each must sit nearer its fellows than anything else, or be aligned with them, or be under one heading. Ergostat has
no boxes (invariant 13), so space, alignment and headings are all it has.

**Why the existing terms can't say it.** `family` counts a family split across rows, and the critic's gap-ratio rule
checks one ratio. Neither gives the probability of the wrong grouping, nor sees alignment or headings.

**Formula.** For each member of an intended group: its nearest fellow (gap `a`, edge to edge) against its nearest
outsider (gap `b`).
- If `b ≥ a`, `log-odds = 10.3·(b/a − 1)`; otherwise `−10.3·(a/b − 1)`.
- Add `1.08` for an alignment with the fellow and subtract `1.08` for one with the outsider.
- Add `±3` for a shared heading (common region).

`p_misgroup = 1 − σ(log-odds)`, per question (noisy-OR).

**Evidence.** Kubovy, Holcombe & Wagemans 1998 (the pure distance law: the attraction decays exponentially in
relative distance; past 1.5× the longer grouping is "almost never" seen). Claessens & Wagemans 2005: pooled slope
10.3 (observers 6.8 to 16.8), alignment +1.05 to +1.10. Their equilibrium points are reproduced to within 0.01
(1.129/1.120, 1.094/1.096, 1.066/1.069, 1.077/1.083).

**A finding against the research note.** The architecture's power law (Oyama's α = 2.89, used by the critic's
`gap-ratio` source) gives a 24% chance of grouping along the 1.5× longer distance. Kubovy's "almost never" fits the
exponential law (0.6%). The two laws need very different gutter ratios for P ≥ 0.9: 1.21 under the exponential law
against 2.14 under the power law. The critic's rule is not changed here: that is the owner's decision.

**Gate: not passed (no data).** The architecture's gate fits these weights on the owner's own "which belong
together" judgements of generated layouts. None exist, and no public dataset labels perceptual groups of panels.
Dots are not panels. Whether `a/b` should be edge gaps or be normalised by panel size is the main unknown: with edge
gaps, 16 px against 24 px is already a 99% call.

**What it would make worse.** Until fitted, it will call sharp verdicts on small gutter differences between large
panels. It ships proposed so that it only explains.

## On chirp's solved Overview (1280, a copy with AI off, 2026-12-06)

- m3.misread: the three cost panels are drawn as sparks, plots 22 px (under the 24 px knee): +4% values misread each
  (E 0.144 weighted).
- m3.grouping: the cost family sits 24 px apart across and 16 px above "What consumed the most". By the law, AI spend
  and CPU bind to the table below (99%, 98%).
- m3.find-off: nothing off in the page's answers at load. The page's only "stuck" was in the navigation, not on the
  grid.
