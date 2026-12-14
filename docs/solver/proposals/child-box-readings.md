# A child system's box on its parent's page: what it may say

Status: **for the owner** (2026-12-07, the page solver's visual review, cycles 31-33). Nothing here is built; no
behaviour changed. An inconsistency found while reviewing the top-level `$system` page, and the options.

## The rule as decided

- *A system's view is about that system* (NOTES.md, 2026-12-01; docs/proposals/hierarchical-views.md): a parent's
  view is what it contains plus one box per child. A stuck goal inside a child reaches the parent's goal table and
  attention only when the parent's own definition of correct depends on it (an edge, or `needs:`); elsewhere only "a
  quiet count on the child's box ('1 goal stuck inside')".
- *A box covers what is inside it* (docs/proposals/model-algebra.md 4.4): a parent's totals add up through the box,
  but "a child's inside parts cannot be chosen through the box".
- *More filters never mean more content* (the owner's narrowing rule): a page shows its query's slice.

The page solver's candidates hold to this since e8c255364 (the top level's base is its view, never `all`; a test holds
each page's candidates to its slice). The rest of the top-level page does not, in five places.

## Where the top-level page reaches inside a child box today

Measured on the demo (aws-sim "chirp", main at e8c255364; `tickets` and `modelling` are children of the top level,
`unsolved-held` a goal inside `tickets`, stuck at 89 against `<= 40`):

1. **`$system | as control`** (a plan section) draws `sys:tickets` as one block, but its reference input
   `ref:top:tickets` writes the child's goal and setpoint: `value: "unsolved-held ≤ 40"`, `rows: [["goals",
   "unsolved-held"]]`, says "the references of tickets, 1: unsolved-held ≤ 40" (ergostat/blockdiagram.py, the
   uncoupled system as one row). Its output names the inside stock (`stock.unsolved-tickets`).
2. **`$system | as dynamics`** draws `system:tickets` as one box whose ports name inside stocks with live values
   ("solved-tickets unexplained 1.51 tickets/min", the residual clouds `unsolved-tickets`, `unanswered-requests`).
3. **The plan's items sections** are asked as `all | materialization K | items ...` for each materialization with items
   (answer.py `_plan`), so the top level lists `ticket` items, the materialization of the `tickets` child.
   (The faults section, `all | materialization ergostat.fault`, is ergostat's own and on every page by decision: not in
   question here.)
4. **The engine's `readers` step.** `$system | drop internal | readers | as table`, a generated candidate inside the
   slice by its text, answers the parts that read what the slice covers, and those include the child's inside:
   `stock.unsolved-tickets`, `flow.tickets-opened`, `goal.unsolved-held` (state "stuck"). Cycle 33's phone led with it:
   the only legible place the stuck goal is named, but by its state alone, not its value. A query that stays in the
   slice by its words answers past it: the narrowing rule is held by the generator's text, not by every step's answer.
5. **The header and the review.** The header counts every stuck goal (`unsolved-held`, `structure-searched`, both
   inside children), and the page review's `[d]` check asks a first-screen panel to convey each. The phone's top
   takeaway, "unsolved-held is 89, holds <= 40" (importance 8.5), is then wanted on a page whose candidates cannot hold
   it; it is conveyed only by the drawings of 1 and 2, which at 390 px are not legible (cycles 29-32: phone 20.7).

So the drawings and the items sections widen past the slice that the candidates keep to. Either the page may say
the child's inside facts (then a candidate should be allowed to say them legibly), or it may not (then the drawings,
the items sections and the header's demand should not).

## Options

**A. A box reading: each goal inside a child, its value against its setpoint.** The systems' rows already have
readings of their inside (rows.py: `state`, `stuck`, `goals inside` = "1 goal stuck inside: unsolved-held",
`inside`). Add one, say `held inside`, that writes each stuck goal inside the box as the control drawing's box already
writes its reference, with the value: "unsolved-held 89, holds <= 40". It is the box's own reading (what the box covers,
4.4), chosen through the box, not an inside part chosen through it: `$system | systems | show name, held inside` is a
table the generator would offer at the top level (it asks every reading of a kind, rows.READINGS), so the phone would
get a legible rendering of its top takeaway with no rule changed and nothing widened. Cost: it says a child's goal VALUE on the
parent, more than the decided "quiet count". The owner decides whether the value is part of the quiet count.

**B. Keep the parent to the count.** The control drawing's child row writes "1 goal stuck inside" (not the goal's
name and setpoint); the dynamics box's ports keep their flows but not inside residuals; the plan's items sections ask
`$system | materialization K | items` (only materializations the view covers); the header's stuck count stays (it is the
install's), but the review's `[d]` check asks only for goals in the page's slice. The page then never wants what it
cannot show. Cost: the top-level page no longer shows where the stuck goal is beyond its box; the owner opens the box.

**C. Declare the drawings' box interface exempt** (a drawing of a box may write its references and ports, 4.4's
"totals add up"), keep the items sections as they are, and take the phone's miss as the drawing's legibility limit.
Cost: the narrowing rule then has an exception the generator does not share.

The reviewer's suggestion: A for the box's reading (it uses the words the drawing already writes, and it is a reading
of the box, so the narrowing rule holds), with B's change to the items sections (3) and the `readers` step (4), which are plain widenings. Either
is a language or rule change: the owner's.
