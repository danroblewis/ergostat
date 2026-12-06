# Proposal: M6, motor, interaction and foraging (four terms)

Status: `m6.targets` and `m6.reach` **component-validated** (their gates passed on held-out public data; not admitted:
that is the owner's decision); `m6.scroll` and `m6.forage` **proposed** (no data to validate them). All four are
computed and explained on every solved page, weight zero. Module M6 of the reader model
(the layout research's ARCHITECTURE §4.3 M6, motor-interaction.md). Code: `ergostat/web/ui/src/lib/layout/motor.ts`
(the laws and constants) and `lib/layout/readers/m6-motor.ts` (the terms). Offline fitting and validation scripts:
the m6-motor work folder (`fit/fitts_validate.py`, `fit/hick_validate.py`), not in the repository; the data they read
is never committed.

## The principle

Reading a page with filters means acting on it: decide to act, point at the filter, choose a value, then find what
it changed. Each step costs, and the layout sets most of the cost: how big the target is, how far it is from what
the reader was reading, how many values there are to choose among, and whether the panels it narrows are on the
same screen. A filter also saves: without it, every panel that splits on a dimension makes the reader find the one
value's rows by eye, in each panel, every time. A page is better when what it asks the hands and the eyes to do
to reach an answer is less, counted in the same unit as looking (fixation-equivalents).

General, not about any page: the four terms read only the page's links (writer, gesture, readers), each panel's
splits, the geometry of the layout and the skeletons' targets. None names a panel kind, a page or a project.

## The terms

| id | currency | level | what it counts |
|---|---|---|---|
| `m6.targets` | hard | page | a filter whose gesture target is under the floor: 24 CSS px with a mouse, 44 in the narrow band (touch likely there) |
| `m6.reach` | A (per question) | page | one use of each filter in KLM steps: M (decide), P (Fitts from the readers to the target), B B (or a drag), the choice among its n values (Hick-Hyman) |
| `m6.scroll` | A (per question) | page | a scroll and re-find, there and back, for each screenful of a filter's readers off the writer's screen (kept apart from `m6.reach` because it has no data) |
| `m6.forage` | A (per question) | page | for each dimension that two or more shown panels split on and some panel could write: in each panel nothing narrows by it, finding one value's rows by eye ((n + 1)/2 items for a novice, Hick-Hyman for a practised reader, mixed at expertise 0.5) |

**Currency.** Seconds from the laws become actions at λ_A's own rate: one action is λ_A (5) fixation-equivalents of
0.25 s, 1.25 s. So λ_A × A is exactly the KLM time in fixation-equivalents, and λ_A stays the one exchange rate the
owner's picks can move. A decision (M, 1.35 s) is 1.08 actions; a scroll and re-find about 1.8 (the architecture's
prior said "about two").

**The diet rule falls out.** `m6.reach` and `m6.scroll` rise when a filter is added (its use costs) and `m6.forage` falls (the
searches it removes). A filter is worth its place when the second exceeds the first, and the gap grows with the
number of readers, the number of values and the readers' nearness to the writer. This is Pirolli & Card's diet
model (include an item when its profitability exceeds the rate without it), and it replaces the placeholder
`adequacy`'s fixed "log2 of the values × 1.5" with parts that each have a source.

## Why the existing terms cannot express it

The placeholders `motor` (a target under 24 px: 1 demerit), `adequacy` (log2 of a dimension's values over the page)
and `length` (screens) count the same things with no unit and no source for their sizes. None sees that a filter's
readers off its screen cost two scrolls per use, that a drag's release and a click's choice cost differently, or
that a filter with one reader may cost more than it saves. `placement` counts "an unrelated panel between a writer
and its readers"; `m6.scroll` and `m6.reach` give the same idea a measure (the screens and the pointing distance)
without a rule about order. `m6.targets` replaces the placeholder `motor` (same floor, now by band, and on the
skeleton's real target); `m6.forage` replaces `adequacy` (together with `m6.reach` and `m6.scroll`).

## The formulas and constants

- Fitts (Shannon form, MacKenzie 1992): `MT = a + b·log2(D/W + 1)`, `a = 0`, `b = 0.25 s/bit` (throughput 4 bit/s,
  the middle of the ISO 9241-9 mouse range 3.7–4.9, Soukoreff & MacKenzie 2004). `W` is the smaller side of a
  rectangle (MacKenzie & Buxton 1992, as SUPPLE did), and the **hit area**, not the ink (a bar's band, a row).
  `D` is from the readers' mean centre to the target, at most the viewport's diagonal: the pointer never travels
  across a scroll (that distance is `m6.scroll`'s).
- KLM (Card, Moran & Newell 1980): M 1.35 s, B 0.1 s; a click is `M P B B`, a drag `M P B D B` with the release
  `D = 1.4 × P` (MacKenzie, Sellen & Buxton 1991; **from memory, unverified**).
- Hick-Hyman (Hick 1952, Hyman 1953): choosing one of n practised options, `0.15·log2(n + 1)` s.
- Scroll and re-find: `M + Fitts(dy, h) + 2 fixations` (Plumlee & Ware 2006 for "navigation costs seconds";
  **the form and the two fixations are unverified**).
- Search for one value without a filter: novice `(n + 1)/2` fixations, expert `Hick(n)` + one fixation, mixed by
  expertise (Cockburn, Gutwin & Greenberg 2007's interpolation); expertise 0.5 is **a placeholder** until the
  familiarity trace (M5 S-1) exists.
- A fixation-equivalent: 0.25 s (Rayner 1998).
- Floors: WCAG 2.2 SC 2.5.8 (24 px) and 2.5.5 (44 px).

## Evidence (held out, against a baseline and a ceiling)

All numbers from the offline scripts, run 2026-12-06. Datasets were downloaded into a scratch folder, read with
`python3 -I`, and are not in the repository.

| model part | data | held-out result | baseline | ceiling |
|---|---|---|---|---|
| Fitts, the shipped constants (no fitting) | Yamanaka et al. CHI 2023, mouse, 12 participants, 72 participant × D × W cells | R² 0.858, MAE 0.107 s (0.43 fixation-equivalents) | a constant time: R² −0.01, MAE 0.324 s | each participant's own line: R² 0.967 |
| Fitts, fitted on 11 participants, the 12th held out (leave-one-out) | same | R² 0.866 (b 0.27 s/bit in every fold, 3.7 bit/s) | −0.01 | 0.967 |
| Fitts across datasets (MT ~ IDe fitted on the mouse data, predicting another lab's 1D aiming) | Guiard & Olafsdottir 2011 (GO), 15 participants, 359 blocks | R² 0.433 | the mouse data's mean: −0.105 | GO's own line: 0.597 |
| The hit area is the cell, not the ink (the Fitts line from the point cursor predicts the bubble cursor) | Yamanaka 2023, 216 cells | with the effective cell: R² 0.593 | with the ink: R² −0.453; a constant −0.025 | own line on the cell: 0.966 |
| KLM's P | Yamanaka 2023, neutral speed | measured mean pointing time 1.098 s | KLM P = 1.1 s | |
| Hick-Hyman slope (leave-one-participant-out, cell means, N = 1..8) | Cho, Lee & Kim 2026 (Zenodo 24586760, CC BY 4.0), 30 participants × 4 interfaces × 2 sessions | R² 0.319 (pooled slope 0.13 s/bit; 0.143 on the plain interface) | a constant: −0.025 | own line: 0.716 |
| Hick-Hyman, test → retest a week later (own line) | same | R² 0.683 | | |
| Touch floor (a 2D Gaussian tap scatter, sd fitted by likelihood; miss rate by target size, held-out participants) | Yamanaka 2023 touch, 18 participants, 26,244 taps | R² 0.725, MAE 0.05 | a constant miss rate: R² −0.01, MAE 0.13 | |
| Mouse floor | Yamanaka 2023, neutral speed | misses: 8 px 15.7%, 24 px 4.8%, 70 px 2.4% | | |
| Touch at the floors | the fitted sd, 1.13 mm (Bi, Li & Zhai 2013's finger imprecision is of this order) | 44 CSS px on a phone (6.9–8.5 mm): 0.1–1% misses; 24 CSS px: 12–25% | | |
| A fixation-equivalent | Provo eye-tracking corpus, 84 readers, 219,556 fixations | mean fixation 0.209 s (about 0.24 s with its saccade) | Rayner's 0.25 s | |

What the evidence does **not** cover: the scroll-and-re-find cost, the expertise mix of the search, and the
composition (summing KLM steps per question) on any dashboard. Linear-in-n and log-in-n choice are statistically
tied for n ≤ 8 on the choice data (R² 0.308 vs 0.319), so the data supports the slope, not the log form, for small
lists. Licences: the Yamanaka and GO data come without a stated licence (internal validation only; nothing fitted
from them ships: the shipped constants are the literature's); the choice data is CC BY 4.0.

## The gate (ergostat/layout/gate.py; the numbers are in each status file)

- `m6.reach`: metric = absolute error of pointing time per held-out participant × D × W cell, the shipped constants
  (no fitting) against a constant time. Model 0.107 s, baseline 0.324 s, ceiling (own line) 0.054 s; paired gain
  0.217 ± 0.025 s (passes: > 2 SE), 0.80 of the way from baseline to ceiling. Transfers: GO 1D aiming 0.328 vs 0.472
  (ceiling 0.286); the Hick choice data 0.097 vs 0.120 (ceiling 0.061). **Component-validated.** The KLM M (1.35 s)
  is a declared constant, not tested here.
- `m6.targets`: metric = absolute error of the touch miss rate per held-out participant × size cell, the Gaussian
  scatter against a constant rate: 0.051 vs 0.128, gain 0.077 ± 0.015. **Component-validated** on the touch side; the
  mouse side has three sizes only (no curve fitted). The floors that ship are WCAG's, not fitted.
- `m6.scroll`: no data. **Proposed.**
- `m6.forage`: no data. **Proposed.**

The ergostat-native checks that would admit them (ARCHITECTURE §4.3 M6, §7): brushes or clicks on a filter not
followed by a scroll to its off-screen readers (the foraging prediction: a high between-patch cost keeps the reader
in the patch), and back-and-forth visits between a writer and its readers when they are juxtaposed. Both need
`panel.used` and `scroll` events, which do not exist yet.

## What it would make worse

- Pages with many filters on one screen are favoured over long pages whose filters are far from their readers; a
  page that should be long (an archive read top to bottom) pays for its scrolls only through its filters, so it is
  not pushed shorter by this module.
- A filter with one reader and few values costs more than it saves (the diet rule): `m6.forage` + `m6.reach` would
  prefer no filter there. That is the intended reading of Pirolli & Card, and it may disagree with an author who
  wants the filter for its own sake (an author's link in the YAML is fixed and never removed by the solver).
- The pointing part prefers a writer near its readers, logarithmically: weak by design (Fitts makes distance cheap;
  0.25 s per doubling).
- The expertise 0.5 overstates the search cost for a familiar page and understates it for a new one.

## Budget

Page level, measured in node on chirp's Overview (24 panels; median of 7 runs, a busy machine): on a warm input
(geometry and questions built) targets 0.1–0.2 µs, reach 1–3 µs, scroll 2 µs, forage 7–30 µs; all four on a cold
input, the substrate included, 25–58 µs. The architecture's page-level budget is 200 µs.

## On chirp's Overview

No filter on the solved page: `m6.forage` alone is non-zero (five panels split on `system`, two values, 0.3 actions
each to find one by eye). A `system` filter there would cost about 2.5 actions a use and 4.2 more to reach the two
readers a screen away, against 0.3 saved per panel: the diet rule agrees with the solver's choice of no filter. With
M6 admitted in memory, a first version of `m6.forage` let the solver fold the four panels to avoid it; it now counts
folded panels too, and the layout is unchanged.
