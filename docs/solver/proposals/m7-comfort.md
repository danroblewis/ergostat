# Proposal: M7, comfort: visual complexity (one term)

Status: `m7.complexity` **proposed (gate run 2026-12-06: the human link passes, the layout estimator does not; see Evidence)**. Computed and explained on every solved page, weight zero, never voting until
the owner decides (invariant 14). Module M7 of the reader model (the layout research's ARCHITECTURE §4.3 M7,
comfort.md §1–§2, §9). Code: `ergostat/web/ui/src/lib/layout/readers/m7-comfort.ts` (the term and the cheap estimator),
`readers/m7-params.json` (its fitted profile, from our own renders: shippable), `ergostat/layout/comfort.py` (the
post-paint critic, stdlib: the same prediction, and the edge density measured on a screenshot). Offline fitting and
validation scripts: the m7-comfort work folder (`offline/features.py`, `fit_savoias.py`, `collect.py`,
`calibrate.py`, `gate_m7.py`), not in the repository; the data they read is never committed.

## The principle

A page that looks busy is judged worse at first sight (Lindgaard et al. 2006: at 50 ms; Tuch et al. 2012: at 17 ms,
complexity first), and clutter is the strongest single predictor of deliberate aesthetics (Miniukovich & De Angeli
2015, −.51 at 4 s). Appeal falls steeply only at high complexity and barely at low (Reinecke et al. 2013), so busyness
should cost only above a ceiling. The comfort the solver can control is how much visible structure (edges: strokes of
text, marks, rules) its layout puts on the first screen. General, not about any page: the term reads only the page
geometry (each placed panel's skeleton parts by role) and the fold; it names no kind, page or project.

## The term

| id | currency | level | what it counts |
|---|---|---|---|
| `m7.complexity` | C | page | the first screen's predicted edge density ρ̂ (edge pixels per pixel, width × fold); its value is the share of excess over the ceiling, max(0, ρ̂ − c*) / c*; aspiration 0 (Simon: `complexity_hat ≤ c*`) |

**The estimator** (the architecture's visual profile, reduced to part roles so it needs no new component code): a
panel's edges = Σ over its skeleton's role groups (text weighted by 14 / font size, a chart's marks, a drawing's
marks, table rows, axes, an estimated frame's body) of an edge density × the area the group covers, plus edges per px
of the panel's width (its title line and rule). The first screen sums them above the fold; white space and gutters
add none. Six densities and one width rate, fitted by non-negative least squares on ergostat's own pages.

**Said, weight zero:** the structural counts the architecture names (alignment lines of first-screen panels within
4 px, Miniukovich's G2; the rows; the imbalance of predicted ink left/right and top/bottom, Ngo's balance on ink
mass). They are in the term's sentence and do not change its value: nothing licensed exists to validate them (below).

**Currency.** C at λ_C = 1: a first screen twice the ceiling costs one fixation-equivalent. Small on purpose: no
published model links complexity to *understanding* (comfort.md §12.3); M7 keeps the page from getting in the way.

**c\*, declared:** the 75th percentile of the measured first-screen edge density of ergostat's own rendered pages
(53.6‰): the busiest quarter of what ergostat draws today costs, the rest does not. To be replaced by a fit to
the owner's one-time flash ratings (30–50 pages, about 10 minutes; ARCHITECTURE §M7, §10.8).

## Why the existing terms cannot express it

The placeholders `waste` and `stretch` count white space that carries nothing; nothing counts the opposite: a page
whose first screen is crowded with ink (a wide table of many rows, many sparklines, a dense chart beside another).
`hidden` and `omitted` push the solver to show more, whole; nothing pushes back when showing more makes the first
screen busier than readers are comfortable with. `m7.complexity` is that counterweight, in its own currency. It
replaces no placeholder.

## Evidence

Two links, both held out.

**1. Edge density tracks human complexity judgements** (SAVOIAS, Saraee, Jalal & Betke 2018: 1,420 images,
Bradley–Terry scores from 37,000 pairwise crowd comparisons; research only: its visualisations are MASSVIS images;
nothing fitted on it ships, and edge density has no parameter to fit for a ranking). Per image, the share of the
other images of its category that the measure orders as the crowd did (0.5 is chance):

| SAVOIAS category | edge density | coverage (baseline) | JPEG bits/px (reference) | ten raster features, fitted (ceiling) |
|---|---|---|---|---|
| visualisations and infographics (200) | 0.775 | 0.620 | 0.764 | 0.785 |
| adverts (200) | 0.769 | 0.686 | 0.772 | 0.806 |
| interiors (100) | 0.727 | 0.649 | 0.745 | 0.731 |

Edge density beats coverage by 0.155 ± 0.013, 0.083 ± 0.012 and 0.079 ± 0.020 (paired, bootstrap SE): more than two SE in all three. It is as good as JPEG size (Donderi's description length), and within 0.01–0.04 of the fitted ten-feature ceiling.

The structural counts (Reinecke's five X–Y-cut counts with his published standardised weights) do not transfer to
SAVOIAS (Spearman −0.03, 0.22, −0.17): its images are infographics, adverts and rooms, not grids, so an X–Y cut finds
one leaf in a dense picture. Refitted, the five counts reach 0.52/0.66/0.32; with edge density and five more raster
features 0.74/0.76/0.60 (the ceiling column). That is why the term counts edges and only says the structural counts.

**2. The layout predicts the drawn page's edges** (ergostat's own renders: a copy of chirp, AI off, 74
page renders (pages × widths × themes), each with its solver dump, its panels' DOM boxes and its screenshot; 5 folds held out by
page). The profile is fitted on panels whose solver box matches the drawn one; it is scored at the page level, as the
term runs:

| first screen, held out by page | profile (the term) | one density per panel (baseline) |
|---|---|---|
| Spearman with the measured density | 0.67 | 0.66 |
| Pearson | 0.69 | 0.58 |
| mean absolute error (‰; measured mean 38.3‰) | 17.7 | 17.3 |
| 1 − relative error (the gate's metric) | 0.307 | 0.213 |

Panel level (held out): Spearman 0.78 against 0.73; median relative error 0.35 against 0.42. **The estimator does not beat the baseline by two standard errors: the gate fails, and the term stays proposed.** The main cause measured here is the geometry the term reads, not the profile: of 177 drawn panels, only 28% have a solver box within 1.5× of the drawn box's area (median factor 2.5×): the skeleton's heights for estimated kinds, folded rows drawn open, a grid row's stretch.

## What it would make worse

- It pushes against showing more on the first screen; `hidden`, `omitted` and M8's coverage push the other way. With
  λ_C = 1 and the ceiling at the 75th percentile, it should only decide between layouts that are otherwise close.
- Edge density is a property of what the data draw (a noisy series has more edges than a flat one); the profile sees
  only roles and areas, so a panel whose data are unusually busy or empty is mispredicted (the residuals above).
- It reads the solver's geometry: where the skeleton's heights are not the drawn ones (estimated kinds; a grid row's
  stretch), the first screen it scores is not the one drawn. That error is the geometry's and is reported apart.
- Text-heavy pages: edge measures overrate them (Reinecke's 7.42 predicted vs 5.63 rated). Ergostat's pages are
  text- and number-heavy, so c* is set from its own pages, not from general web pages.

## What it needs before it votes

The owner's flash ratings to fit c* (and to test the structural counts); his pairwise picks to show its ablation is
not negative; then his decision.
