# Proposal (review 3): earns its place

Status: **proposed** (2026-12-07, the page solver's visual review), off by default: the family `earns its place` in
`ergostat/layout/z3page.py`, given up just before `conveys something` when switched on, listed as proposed in
docs/SOLVER-RULES.md and docs/solver/THRESHOLDS.md. For a review by someone else, then the owner.

## The principle

Every panel on a page says something its data makes true: at least one takeaway drawn from data, not only an absence
("none of 20 items off", "readers held steady at 0"), a list's bare size ("2 rows", "1 stocks") or a list of ids. A
panel that says only that it exists is a lonely panel (the owner: no empty or lonely panels; option (c): a bare count
is worth next to nothing).

## Why the facts and rules cannot say it today

`conveys something` asks for any takeaway, and a bare count is one (importance 0.1 since option (c)). On the
materialization page (`/query?q=$system | materialization routed-ticket`, review/c5 ledger) the first screen held "parts: 2
rows" (12 wide), "readers: 1 stocks" (6 wide) and four flat-zero sparklines: 79 % of the first screen's area on panels
whose best drawn takeaway is under 3. Nothing removes them: `no holes` wants the first screen covered and these are
cheap cover; the importance they add is near zero, but nothing costs their inclusion either. Option (c) fixed their
weight; what is missing is that a panel must carry weight at all.

## Formula

For each candidate p: `included[p] -> OR(conveys[p, t] for t in p's takeaways with content not in {absence,
existence, identifier})`.

## Evidence

The captured materialization body solved offline (review/tools/resolve.py), before the forecast table's columns fix:

| | off (today) | on |
|---|---|---|
| panels | 17 | 4 |
| page length | 3,446 px | 429 px |
| first screen's holes | 4.5 % | 4.5 % (of a 429 px page) |
| importance on the first screen | 34.1 | 21.3 |

On: the scopes table, the kinds table, the writers table (its route-ticket and rule rows) and the writers' sparkline
(stepped). The first screen's importance falls because the absences it no longer counts were most of it (the flat
cost chart's 5.0 is "its own held steady at 0" and three more absences). The page is short and says only what is so.

## What it could make worse

- A page whose only content is a quiet list (a materialization with no activity) shows almost nothing: the empty is said
  by the slice line ("none") rather than by panels. The owner may want "all quiet" said once, in one panel.
- With `no holes` on, a first screen with fewer candidates is harder to fill: the holes' level is loosened sooner.
