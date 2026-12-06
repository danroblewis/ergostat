# Proposal: the page solver's rules over the scope graph

> **Status: proposed (2026-12-06), off by default.** Implemented in `ergostat/web/ui/src/lib/layout/terms.ts`
> (`PROPOSED`, `termsFor`) and `solve.ts` (`optionsOf`'s separable rule), used only when a page asks
> (`solve(page, {proposed: true | [ids]})`; in a browser, `localStorage["ergostat.layout-proposed"] = "1"`, or the ids
> comma-separated). Invariant 14: a new rule is written up, reviewed by someone else and decided by the owner.
> Reviewer's verdict: *not yet reviewed.* Weights are placeholders, modest, for the owner to pick.

## What it rests on: facts, not rules

The facts are added freely and are on by default (they change no score): each candidate panel may carry a **scope**
(`PanelFacts.scope`: an id, a view, an element set of model part ids, and the truly separable parts it falls in),
from the model query's scope graph (`ergostat/modelquery/scopes.py`; docs/proposals/model-shaped-pages.md): the
scoped candidates (`candidates.py` `scoped`) carry theirs, and a drawing cut into parts carries its segment's. The
scope graph is a graph, not a tree: a dynamics part, a control part and a lifecycle overlap where they share stocks
and flows, and the relations between panels are read from those overlaps (the Jaccard index of element sets), never
from membership in a hierarchy. Nothing in the rules names a model, a part, a view's meaning or an example.

## The rules proposed

Four soft terms and one hard rule. Two generalise existing terms (say so to the owner first: prefer these); two are
new.

### 1. `together` (new): proximity by overlap; separable parts not interleaved

*Principle:* Gestalt proximity (things that belong together are seen near one another) and Tufte's "adjacent in space",
read off the model: what the model joins, the page puts near; what the model keeps apart, the page does not
interleave.

*Why the existing terms cannot:* `placement` charges only a filter's writer and its readers apart; `family` only a
titled row's siblings. Neither knows two panels are about the same stocks.

*Formula:* over shown panels with a scope, in reading order (rank r): `Σ_{i<j} J(i,j) · max(0, |r_i − r_j| − 1) / n`
plus, for each truly separable part P, the panels between its first and last panel whose parts are disjoint from P
(one each: A B A costs 1). Weight 0.5.

*Evidence:* the owner, 2026-12-06 ("those graphs can be used as scopes to scope other panels"; sections "can be
emergently separated by the layout solver if the layout solver is aware of it"). Sections are not laid down: when
this term outweighs `length`, `waste` and `stretch`, runs of one part form; when it does not, one grid.

### 2. `multiples` (generalises `family`): like parts drawn alike

*Principle:* small multiples (Tufte): one question asked of several parts reads as one figure when each is drawn the
same way, in the same columns.

*Why not `family` as it is:* `family` is limited to a titled row's panels whose queries differ only in `show`. This is
the same rule with "siblings" read as "one question (`view`) asked of different scopes". If the owner prefers, it
replaces `family`'s sibling test rather than standing beside it.

*Formula:* per question asked of two or more scopes: (distinct spans − 1) + 0.5 (distinct forms − 1) + 0.5 for each
panel in another row not in the first's column. Weight 0.5.

### 3. `spine` (generalises `coverage`): every part of the organising view represented; the view explored

*Principle:* coverage (ARCHITECTURE M8): a page should say something of every part of what it is about. `coverage`
counts *questions*; this counts *the model's parts*.

*The spine:* the views that cut the page's slice into two or more parts (dynamics, control, process, model, loop,
lifecycle: from the scopes of every panel the search may use) are each a candidate spine. The term is the least, over
those views, of the share of the view's parts no shown panel is about (its scope is the part, or overlaps it by
Jaccard ≥ 0.5). So the search, which scores whole layouts, also chooses which view's segmentation organises the page;
the term says which (`spine control: 3 of its 3 parts shown`). When a candidate's addition lowers it, that counts as
"answering" for the search's add moves, as coverage and adequacy do.

*Formula:* `min_V missing(V) / |parts(V)|`. Weight 1.

### 4. `sameParts` (generalises `redundancy`): the same information of the same parts

*Principle:* redundancy (R-3): the same thing read twice. `redundancy` compares query texts; two scoped queries of
different text can ask one question of the same parts (a part the same in two views).

*Formula:* 1.5 for each pair of shown panels of one kind asking one question with element sets of Jaccard ≥ 0.9.
Weight 1.

### 5. Hard rule `separable-links` (new): no filter between truly separable parts, except time

*Principle:* a selection in one part says nothing of a part the model does not relate to it; a link between them
narrows by a coincidence of names. Time is the page's.

*Rule:* in `optionsOf`, a reader is not offered to a writer when both have scopes, their truly separable parts are
disjoint, and the dimension is not `time`. Open question for the owner: whether an attribute both parts carry (a
field, a system) may link them too.

## How each was checked

`tests/test_layout_scopes.py`: the default rule set never reads a scope (a page with and without scope facts scores
the same); each proposed term charges what it says on layouts written out (the critic), never by checking what a
page comes out as; the hard rule removes cross-part links from a case where the default rules make one.

## What it does not do yet

- `apart` (a group gap where two separable parts meet): the row breaker's runs are fixed before it breaks rows; a gap
  chosen by the solve needs the breaker to consider a run break at any scope boundary, a change to the search, not a
  rule. Not built.
- Causal order inside a part (`causal`, model-shaped-pages.md 4.2): needs each element's rank in the condensation, a
  fact not yet computed.
