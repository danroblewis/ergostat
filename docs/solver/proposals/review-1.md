# Proposal (review 1): no wider than needed

Status: **proposed** (2026-12-07, the page solver's visual review), off by default: the family `no wider than needed`
in `ergostat/layout/z3page.py` (a preference, read in solve's preferences), listed as proposed in
docs/SOLVER-RULES.md and docs/solver/THRESHOLDS.md. For a review by someone else, then the owner.

## The principle

A figure is drawn no wider than it needs to say what it says. When two renderings of one panel convey the same
takeaways, the narrower is preferred: the rest of the row is left to another figure, or the page is shorter. This is
the accepted `stretch` term of the page's first solver ("a panel is no wider than its content needs", the owner,
2026-12-06: "it's just wide because my window is wide"; Tufte), stated for the constraint model.

## Why the facts and rules cannot say it today

The page model has no preference on a panel's width. Its capacities (`fits`, `page length`, `no holes`) bind only the
first screen and the page's length; below the fold nothing prices width, so among renderings that convey the same
takeaways the master picks any width that satisfies the rules. Dominance pruning only compares renderings at the same
span. No fact is wrong: a 12-wide chart and a 4-wide one do convey the same thing; what is missing is the preference.

## Formula

For each candidate p and each of its options o (a rendering at a span): with `narrowest(p, S)` the least span among
p's options conveying exactly the takeaway set S, a soft literal `not at[p, o]` of weight 1 whenever
`w(o) > narrowest(p, conveys(o))`. Weight 1 puts it with the stability of a span, below the own component (3), the
stability of a place (2) and the first screen (by importance): it never moves a panel off the first screen or swaps a
section's component, it only narrows one when nothing above it cares.

## Evidence (before)

`/query?q=$system` at 1440 (review/c3/system-1440-full.png, the model's layout, 03:31): the cost chart ("its own 0,
modelling 0", every point 0) drawn 12 wide and 326 px tall below the fold; its 4-wide renderings convey the same
takeaways (its own and modelling held steady at 0). The materialization page (review/c3/materialization-1440-full.png): the
same chart 8 wide, 163 px, its sparkline rendering conveying the same.

## Evidence (after)

The captured `$system` body solved offline with the family off and on (`review/tools/resolve.py`): see the numbers
appended below by the review.

## What it could make worse

- A chart whose wide form shows its shape better (a long window's detail) but conveys no further takeaway is drawn
  narrower: the takeaways do not see detail. Where detail matters it should be a takeaway (a peak, a step), which the
  wide form then conveys and the narrow one does not, and the preference does not bind.
- Narrow panels side by side leave more short columns for masonry to pack below the fold: more, smaller holes there
  (the first screen's holes are bound by `no holes` already).

Measured (the owner's captured `$system` body, 80 candidates, solved offline at the band's 1150 px grid, 2026-12-07):

| | off (today) | on |
|---|---|---|
| page length | 3,914 px | 3,379 px (−14 %) |
| first screen's holes | 8.8 % (its level loosened to 10 %) | 5.2 % |
| importance on the first screen | 99.4 | 98.8 |
| panels placed | 29 | 29 |
| the flat cost chart | left out | 3 wide, 50 px (its sparklines) |
| solve | 237 s | 180 s |

## Review

(For a reviewer other than the author.)
