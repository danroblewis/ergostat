# Proposal: a fresh model query language (slices, steps and the slice picture)

> **Status: a design for the owner's decision (2026-12-16). Nothing in `ergostat/` is built or changed.** It starts
> from a clean sheet: the owner's decided rules (CLAUDE.md invariant 15, rules 1 to 12; NOTES.md "A new language and
> engine"), the data as stored (the record, the item folds, the readings) and the model as declared (`ergostat/spec`),
> and the established theory cited in Appendix A. It takes nothing from today's engine (`ergostat/modelquery`) or from
> `query-language-v2.md`: not their semantics, step words, algorithms, cut-offs or structure (Appendix E says what was
> left and why). An executable reference interpreter of these semantics, with property tests of every law and one
> test per category of the 2026-12-16 audit, is in the scratchpad (`qlang/`, Appendix F). The review is
> [query-language-fresh-review.md](query-language-fresh-review.md); its must-fixes are fixed and marked *(review N)*,
> and Appendix H lists every finding and what was done.

## 0. In twelve lines

1. **The data is a typed, temporal property graph**: members of kinds, a containment **forest**, labelled relation
   edges, attributes, and timestamps on the record (events, moves, readings). Section 2.
2. **A slice is a set of held members and one window**: every timed member is in the window. The containers above the
   held members that are not held are its **context**, derived, drawn as frames, never held and never a step's seed
   *(review 1)*. Nothing else: no focus, no rows, no shape. Section 3.
3. **Every narrowing is an intersection with a set fixed by G and the step's text** (`H ∩ ↓X`, `H ∩ Surv_φ`,
   `H \ ↓X`): a member is kept with its contents or removed with them. `between` is the one narrowing that depends on
   the slice. `follow` is the only widening; `during` sets the query's one window. Section 3.
4. **Contents come with a thing; relations come only by `follow`.** There is no radius anywhere: a relation is
   walked when written, as far as its path expression says, and the cut ones are counted at the boundary.
5. **Paths are regular path expressions** (`follow ^serves/contains/source`, `follow caused-by*`), evaluated by the
   standard product-automaton search with endpoint semantics: exact and polynomial, never a hop limit.
6. **`between A and B`** keeps every member on a simple path between A and B (exact, linear, by biconnected
   components), or on a walk matching `along R`. Never one shortest path.
7. **The slice picture is the main output**: a query with no `as` answers with the picture's data, a defined
   function of the slice and its trail (containment with volumes, relations inside and cut, time, what each step
   cut). Section 5. `as` is optional and draws one particular figure.
8. **Exact by default**: every number is counted over the whole slice. The only bounds are drawing options a
   person sees and changes (`first 20` rows, 24 time buckets); none feeds a number.
9. **Laws, proved and tested**: narrowing never grows; every step is monotone, so inserting a narrowing anywhere
   never grows the answer; narrowings are idempotent; tests commute; `follow` stays within the start; every step
   returns a slice; every rendering draws every slice. Section 8.
10. **Reflective**: `meta` and `meta (Q)` start from the metamodel, a graph in the same data model, counted over Q's
    slice; its kinds, relations, attributes, values and next steps are queried with the same steps. Section 7.
11. **Eight hand-written words** (`where`, `without`, `during`, `at`, `follow`, `between`, `as`, `meta`) and three
    starts (`all`, a system, a group); one generated plural noun per kind, and one generated relation name per relation.
12. **A new engine** beside `ergostat/modelquery`, on the same stores, tested against the reference interpreter
    (Appendix G).

## 1. The core

```
query   = start ( "|" step )* [ "|" "as" rendering ]
query   = [ "budget" DURATION ":" ] start ( "|" step )* [ "|" "as" rendering ]
start   = "all" | SYSTEM | "meta" [ "(" query ")" ] | "(" query ( ";" query )* ")"
step    = NOUN [ NAME ( "," NAME )* ]              generated: one plural per kind (materializations lead, cell)
        | "where" TEST                             keep what passes (or is not tested), with its contents
        | "without" NOUN [ NAME, … ]               remove the named members and what they contain
        | "during" ( LENGTH | TIME "to" TIME )      the query's one window (wherever written)
        | "at" TIME                                the query as of TIME (the timeslice G_t)
        | "follow" PATH                            add what the path reaches from the held members, with its contents
        | "between" NOUN [NAME, …] "and" NOUN [NAME, …] [ "along" PATH ]
                                                   keep what lies on the paths between two sets
PATH    = PATH "/" PATH | PATH "," PATH | PATH ("*" | "+" | "?" | "{" n "}" | "{" n "," [m] "}")
        | "^" REL | REL | SCOPE "." REL | "contains" | "in" | "(" PATH ")"
TEST    = TEST "or" TEST | TEST "and" TEST | "not" TEST | ATTR OP VALUE | ATTR "in" "(" VALUE, … ")" | "has" ATTR
ATTR    = [ SCOPE "." ] NAME                       SCOPE: a kind, or a materialization for its items
rendering = R [ "of" NOUN ] [ "by" ATTR, … ] [ MEASURE, … ] [ "sorted by" ATTR [ "desc" ] ] [ "first" N ]
MEASURE = "count" | ("min" | "max" | "mean" | "sum" | "p50" | "p90" | "distinct") ATTR
```

`SYSTEM` is sugar for `all | systems SYSTEM`. `REL` is a relation's name or its declared inverse name (a name two
relations share walks both, and the picture says so); `SCOPE.REL` walks only the edges whose source is of that scope
(`cell.reads`) *(review 5)*. `r{n}` is `r{n,n}`; `r{n,}` is n or more; `r{n,m}` with m < n matches nothing and says so
*(review 4)*. `OP` is `=`, `!=`, `<`, `<=`, `>`, `>=`, `~` (a regular expression; one that is not valid matches as
the text it is). Values are read as written *(review 9)*: `0.5008` equals the stored number 0.5008 exactly; `true`
and `false` are booleans; any other word is text, compared exactly, case included; `<` and the like order numbers
and times only, and are unknown on text. `at T` and `during` may be written anywhere and apply to the whole query
(rule 8); `as of` is spelled `at`, so `as` only ever begins a rendering *(review 5)*. `budget D:` is a prefix, not
a step (Section 10). **A word that is not a step** (`wher a = 1`) is no step: the slice is unchanged and a note says
so *(review 10)*; a known noun with a name the model lacks keeps nothing of that kind, and the picture says which
step lost it.

**Built by clicks.** Every name the picture or a rendering shows is a step, and a click appends it: a kind appends
its noun, a member `NOUN NAME` (qualified by its container's name when the bare name is ambiguous in the start:
`states lead.read`; an item by its materialization, never its state, which moves: `items lead.x` *(review 8)*), an
attribute value `where S.A = V` (scoped to the kind or materialization the value was counted on, so the click keeps
exactly the count shown: *review 3*), a cut relation at the boundary `follow REL` (or `follow ^REL`
for one that points in), a next step from `meta (Q)` its text. Options of `as` are choices the page offers from
`meta (Q)`: the kinds held for `of`, the attributes of that kind for `by` and `sorted by`, its numeric attributes
for the measures (rule 4).

## 2. The data model

**Metamodel.** `M = (K, ≺, Λ, α, T)`: a finite set of kinds `K`; the containment schema `≺ ⊆ K × K` (`k ≺ k′`: a
member of kind k may contain one of k′), acyclic; relation labels `Λ`, each with its signature `sig(l) ⊆ K × K`
and a cardinality; the attributes `α(k)` of each kind, with types; the timed kinds `T ⊆ K`. Appendix B lists
ergostat's, each derived from the stored data or the spec and checked on code-split.

**Graph.** `G = (N, κ, ν, A, π, R, τ)`:

- `N` a finite set of members; `κ : N → K` the kind; `ν : N → names` the name (unique among its container's
  members of its kind; the qualified name is the container path, `lead.read`);
- `A(n, a)` the value of attribute `a` on `n`, partial (a missing attribute is unknown, as SQL's null);
  `id`, `name`, `kind` are attributes of every kind (a stored field of the same name is read first);
- the **scope** `sc(n)` is the kind, except for an item, whose scope is its materialization: `α(sc)` is what that
  scope declares, so lead's items have lead's fields and no others *(review 3)*;
- `π : N ⇀ N` the container: **each member has at most one**, `κ(π(n)) ≺ κ(n)`, and π has no cycles, so
  containment is a forest. Its roots `ρ(G)` are the systems the model declares. `↑n` is n with its ancestors,
  `↓n` n with its descendants;
- `R ⊆ N × Λ × N` the relation edges, `(a, l, b) ∈ R ⇒ (κ(a), κ(b)) ∈ sig(l)`;
- `τ : N ⇀ ℝ` the time, defined exactly on the members of timed kinds.

**What is contained** (the owner's direction): system ⊃ part (stock, flow, auxiliary, parameter, sensor,
controller, valve, block, goal), system ⊃ materialization ⊃ state, field, kind of event; state ⊃ item (its state
now; a materialization ⊃ item when it declares no states); item ⊃ event entry, move; part ⊃ reading. **The record is
held as entries**: an event folded into two items is two members, one inside each, each carrying the event's id
(`event`) as an attribute. This is how the item index stores it (one `item_events` row per item and event), it keeps
containment a forest (so each member has one chain, and `v_φ`, `top` and the quotient of `between` are well defined), and distinct events are still counted exactly
(`distinct event`). An event no item folds is held by its system.

**Time.** Event time is valid time (Snodgrass and Jensen). `G_t`, the graph **as of t**, is the timeslice: the record
with `τ ≤ t`, and every item and its attributes the fold of its events with `τ ≤ t`. A query is evaluated on `G_now`,
or on `G_t` under `at t`. The **window** `W = [w₀, w₁]` bounds the timed members only; items, parts and the schema
are never bounded by it (an item exists, or not, as of t). `now` is the clock when the query runs (a dashboard reads
it once per refresh); the reference interpreter takes the newest time in G *(review 9)*. When the page gives no
window, W is the record's extent `[min τ, max τ]` over G, so every picture of one model shares one time axis
*(review 6)*. The record's "kind of event" is the kind `eventkind` (noun `eventkinds`), so `kinds` stays meta's
*(review 8)*.

## 3. The slice and the steps

**Slice.** `σ = (H, W)` with `H ⊆ S₀` the **held** members and a window W such that every held timed member is in
W: `n ∈ H ∧ κ(n) ∈ T ⇒ τ(n) ∈ W`. The order: `σ₁ ⊑ σ₂ ⇔ H₁ ⊆ H₂ ∧ W₁ ⊆ W₂`. The **context** of a slice is
`ctx(H) = ↑H \ H`: the containers above held members that are not held. It is a function of H, drawn as frames so
every held member is seen where it lives, and it is never held: no step reads it, seeds from it or keeps it, and no
count includes it *(review 1, 2)*. (The first draft kept the context inside S, as ordinary members; findings 1 and 2
of the review are what that did, and Appendix E owns it.)

**The start.** `all` is every member below the user's systems (ergostat's own system is a start of its own),
`SYSTEM` the members below it, `(Q₁; …)` the union of the parts' held members, `meta (Q)` the members of the
metamodel graph of Q (Section 7). **`S₀`**, the start's members in the query's window, is what `follow` may reach:
for `all` and `SYSTEM` their members; for a group, the union of its parts' `S₀` (not of their answers), so `(Q) |
s` is the same query as `Q | s` *(review 5)*. A group's parts are evaluated on one graph: a group of `meta (…)` and
a model query is the disjoint union of the two graphs, with their kinds kept apart.

**Sets fixed by G.** For a kind k and names ns, `X = {x ∈ N : κ(x) = k ∧ (no ns ∨ some qualified name of x is in
ns)}` (over G, not the slice). `↓X` is X with everything it contains. For a test φ, x is **tested** when `sc(x)`
declares an attribute φ names and φ's scope, when written (`lead.state`), is `sc(x)` or `κ(x)`. `v_φ(x)` is the
verdict of the nearest tested member in x's chain `x, π(x), π²(x), …` (pass when `⟦φ⟧ = true`; fail when false or
unknown), or *none* if no member of the chain is tested. `Surv_φ = {x ∈ N : v_φ(x) ≠ fail}`. Every one of these is
fixed by G and the step's text: none reads the slice.

**The steps**, each a function `Slice → Slice` (`σ = (H, W)`):

| step | definition |
|---|---|
| `NOUN [n₁, …]` (kind k) | `σ′ = (H ∩ ↓X, W)` |
| `where φ` | `σ′ = (H ∩ Surv_φ, W)` *(review 2, 3)* |
| `without NOUN [n, …]` | `σ′ = (H \ ↓X, W)` |
| `during I`, `at t` | not steps in the order: the query's window is `W_q = W_page ∩ ⋂ I` over every `during` in the query, sub-queries included (and `≤ t` for `at t`), applied at the start: `H₀ = {x ∈ start : κ(x) ∉ T ∨ τ(x) ∈ W_q}`, `S₀ = H₀` |
| `follow r` | `E⁺_r` the pairs joined by a **non-empty** walk in `G[S₀]` whose word is in `L(r)` (Section 3.1); `T = E⁺_r[H]`; `σ′ = (H ∪ (S₀ ∩ ↓T), W)` *(review 1)* |
| `between X₁ and X₂` | `A = H ∩ ↓X₁`, `B = H ∩ ↓X₂`; P the members on a simple path between A and B in the undirected relation graph of H, each member of `X₁ ∪ X₂` taken with its contents as one node (Section 3.2); `σ′ = (H ∩ ↓P, W)` |
| `between X₁ and X₂ along r` | `P = {n ∈ H : n lies on a walk in G[H] from A to B whose labels spell a word of L(r)}`; `σ′ = (H ∩ ↓P, W)` |
| `as R …` | not a step: `Slice → Drawing` (Section 6) |

**Why `where` reads this way.** A member is tested only when its scope declares an attribute the test names (states
have no `serves`, so they are not tested; lead's items are; question's items are not, because `serves` is lead's
field). A tested member that fails is removed **with its contents** (an item takes its event entries), and contents
that are tested themselves are judged by their own value (the nearest test wins). Untested members stay. So
`where` keeps what passes or is untested, removes what fails, and never adds; and because `Surv_φ` is fixed, it is
an intersection, which makes L1, L2, L4 and L5 immediate *(review 2)*. A test meant for one kind says so:
`where event.type = read` tests events only, and leaves blocks and fields, which also declare `type`, alone. The
page's clicks always write the scoped form *(review 3)*.

### 3.1 Relations and paths

A path expression r is a regular expression over the labels, their inverses `^l`, and the containment edges
(`contains` down, `in` up). Its relation is the standard one of regular path queries: `(a, b) ∈ E_r` iff some
walk from a to b spells a word of `L(r)`. It is evaluated by the product construction (Mendelzon and Wood): r
becomes an NFA (Thompson), and a breadth-first search over (member, state) pairs from `S × {q₀}` finds every
member reached in a final state by at least one edge (the empty walk reaches nothing: `follow r*` adds what r reaches,
never the slice itself *(review 1)*). Bounded repetition `r{n,m}` is n required copies of r's automaton followed by
m − n optional ones (no copy when m = 0). Cost `O((|N| + |R|) · |Q|)`, with `|Q|` the automaton's states. This is
**endpoint semantics**: `follow` adds the ends, never enumerates paths, and needs no hop limit, because the search
visits each (member, state) pair once. Repetition is written: `caused-by*`, `r{1,3}`; a bound appears only when the
query writes one.

### 3.2 What lies between

`between X₁ and X₂` answers "what lies on the path from a goal to a materialization". The default takes **simple
paths** in the undirected graph of the relations among the held members, after taking each end member with its
contents as one node (a materialization reaches its states, items and entries). Deciding whether a node lies on a
simple path between two others is linear in an undirected graph: it lies on one exactly when it is in a block
(biconnected component) on the path between them in the block-cut tree (Hopcroft and Tarjan 1973; Diestel, ch.
3). Two virtual nodes joined to every end of X₁ and of X₂ make one search answer all pairs at once. Cost
`O(|H| + |R ∩ H²|)`. Contracting each end with its contents is a quotient of the relation graph by the partition
"the topmost end at or above a member, else the member"; it is our construction, not a textbook one, chosen so that
"between a goal and a materialization" means the materialization as one thing. Through the record's hubs the answer
is large: `between blocks rank and materializations review` holds 110,910 members, every one on a simple path; the
picture shows them bundled, and open question 3 asks whether the default should be the directed form. Every tie is kept: two shortest paths and a longer third are all "between". `along r` takes
**walks** instead (directed, labels in L(r)): forward reachability from A in the product graph intersected with
backward reachability from B, also linear in the product. Neither depends on the order of members or of edges.

**What was ruled out, and why.** *One shortest path* breaks idempotence and is order-dependent (audit 18). *All
shortest paths* is not monotone: removing a member can make a longer path shortest and add members (so it is not a
narrowing). *Members on a simple path in a directed graph* is NP-complete (Fortune, Hopcroft and Wyllie 1980). *A
ball of radius n* is the arbitrary limit the owner rejected.

## 4. Laws in one place

Section 8 states and proves them; Appendix F lists the property test of each. The ones a user feels:

- **More filters never mean more content** (L1, L3): adding a noun, `where`, `without`, `during` or `between`
  anywhere in a query never adds a member to the answer, even when a `follow` comes after it.
- **The order of tests does not matter** (L5): `where a | where b` = `where b | where a`; `during` anywhere is the
  same query.
- **Saying it twice changes nothing** (L4).
- **`follow` only adds, and only from the start** (L6).
- **Every prefix is a slice and draws** (L7, L8): there is no query that refuses; a word that is not a step is a
  note, a name the model lacks keeps nothing of its kind, a path or a regular expression that cannot be read is a
  note, and the picture says which step lost what *(review 5, 10)*. `(Q) | s` is `Q | s` *(review 5)*.

## 5. The slice picture's data

A query with no `as` answers `Pic(q)`, a function of the answer's slice `σ = (H, W)` and its trail `σ₀, …, σₙ`
(the slice after each step). Every part is exact. `top(n)` is the ancestor of n just below its root (its
materialization, or the part itself), and n itself when n is a root: the level at which relations are bundled
*(review 6)*.

| part | definition | cost (n = \|H\|, m = edges touching H) |
|---|---|---|
| **held** | `#{x ∈ H : κ(x) = k}` for each kind k | O(n), or O(kinds) from count indexes for an index-aligned slice |
| **context** | `ctx(H)`, drawn as frames, counted nowhere | O(n · depth) |
| **containment and volume** | for each member of `H ∪ ctx(H)` with held members below it: `vol(x)[k] = #{y ∈ H : κ(y) = k, x a proper ancestor of y}`, at every depth (the drawing decides how deep to open, and says how much is folded in each box) | O(n · depth) |
| **relations inside** | the edges `(a, l, b) ∈ R` with both ends in H, bundled by `(l, κ(a), κ(b), top(a), top(b))` with counts | O(m) |
| **the boundary** | for each relation and direction with an edge from H to `S₀ \ H`: the edge count, the distinct far members, and **`adds`, exactly what its step `follow l` (or `follow ^l`) would add** (`(S₀ ∩ ↓T) \ H`), by kind; and the stubs bundled by `(l, direction, κ(near), top(near), κ(far))` with edge counts. A stub's click is its relation's step, and the number on the click is its `adds` *(review 6)* | O(m), and O(adds) for `adds` |
| **time** | the timed members of H counted in b equal buckets of W (b a picture option, 24 by default, shown); W is always bounded (Section 2), so every picture of a model has the same axis | O(timed members), or O(b) from per-bucket count indexes |
| **the trail** | for each step i: kept `H_{i−1} ∩ H_i`, cut `H_{i−1} \ H_i`, added `H_i \ H_{i−1}`, by kind and by top, and the window | O(Σ \|H_i\|) |
| **separable parts** | the connected components of `(H, R ∩ H²)` (union-find), invariant 8 | O(n + m α(n)) |
| **notes** | a word that is not a step, a name the model lacks, a relation name two relations share, a path that cannot be read | — |

**Entries and events.** The record is held as entries (Section 2), so an event folded into k items is k members and
counts k times in **held**, **time** and the relations of its entries (code-split's 37,900 events are 144,512
entries; `caused-by` between two events is an edge between each entry of one and each entry of the other). Those
numbers are exact by their definition. Where a person means events, the picture also gives `distinct event` beside
each entry count, from the `event` attribute *(review 6)*.

The picture draws the containment as nested areas sized by volume, the relations inside as bundles between the
tops, the boundary as named stubs with counts (each a click to `follow`), the time strip, and the cut of each step
as a ghost. That drawing belongs to the slice-view design; this section is its data contract, so every number it
shows has a definition and a test (L10).

## 6. `as`: drawing one figure

`⟦as R of k by a₁… m₁…⟧(σ)` draws `S_k = {x ∈ S : κ(x) = k}`. With `by`, it draws the groups of the relational
grouping `γ_{a₁…; m₁…}(S_k)` (exact: min, max, sum, mean over the known values; p50 and p90 by nearest rank;
`count` the members; `distinct a` the distinct values). Without `of`, it draws **every kind held**, one section each,
in the metamodel's order: no kind is chosen for the reader. `sorted by` orders the rows (by id when not given, never
by anything else); `first N` draws the first N rows and says "the first N of M". Neither changes a number.

Each rendering is a total function of the slice: `table` (rows of S_k), `stat` (counts or measures), `bars`
(groups), `graph` (S_k, the relations among them, the boundary stubs), `series` (timed members by bucket, or a
part's readings), `dynamics` (the held stocks, flows, auxiliaries and parameters and their relations), `control`
(the held roles and parts and the signal relations), `process` (the states of the held materializations, the held
items' counts on them, the held moves between them). A rendering whose kinds the slice does not hold draws its
frame and says so, naming the step where they were lost (the trail). Mark ids are monotone in S (L9).

## 7. Reflection

`meta` starts from the **metamodel graph** `MG`, in the same data model: a root `metamodel` containing the kinds
(each containing its attributes, each attribute containing its values), the relations (edges `from` and `to` to
kinds), the words and the renderings; the containment schema is the relation `inside` between kinds. `meta (Q)` is
the same graph with every element counted over `⟦Q⟧`:

| member | attributes | step it appends |
|---|---|---|
| kind | `n` held, `cut` (in the start, not held), `noun` | its noun |
| attribute (per scope: lead's `state`, question's `state`) | `scope`, `n` held members of the scope with a value, `distinct` | `where S.A = …` |
| value (inside an attribute, per scope) | `scope`, `n` held members of that scope with it | `where S.A = V`, which keeps exactly n members of the scope *(review 3)* |
| relation (per signature) | `n` edges inside, `cut_out`, `cut_in` (boundary edges) | `follow l`, `follow ^l` |
| next (inside the kind it acts on) | `text`, `does` (narrows, widens), `keeps` (exact: the members a narrowing keeps, or the members a widening adds) | its text |

So "what does this slice hold, how do its kinds relate, what can I do next and what would each leave" are
ordinary queries: `meta (Q) | kinds | where n > 0`, `meta (Q) | relations | where cut_out > 0 | as table`,
`meta (Q) | next | as table sorted by keeps desc`. `meta` is a start, never a step inside a model query, so it
cannot feed back into the slice it describes. `meta (meta (Q))` is the metamodel of the metamodel graph, a slice
like any other *(review 5)*. The engine computes `meta (Q)` from the same group counts the picture
uses and materializes value members only when a step keeps them (an attribute's values are counted as `distinct`
until then).

## 8. The laws

**Lemma F (fixed sets).** For sets `Z₁, …` fixed by G and the step's text (`↓X`, `Surv_φ`), the steps noun, `where`
and `without` are `H ↦ H ∩ Z` (with `Z = N \ ↓X` for `without`). *Proof.* Section 3: X ranges over G, `↓` is
G's containment, and `v_φ(x)` reads only x's chain in G and its attributes, and whether a scope declares an
attribute, which is fixed by G. ∎ This replaces the first draft's Lemma K, whose operator kept context as held
members and was not order-independent (review 2).

**L1 narrowing.** Each of noun, `where`, `without`, `during`, `between` returns `σ′ ⊑ σ`: an intersection (Lemma F),
`H ∩ ↓P ⊆ H` for `between`, and the window only shrinks.

**L2 monotonicity.** Every step s: `σ₁ ⊑ σ₂ ⇒ s(σ₁) ⊑ s(σ₂)`. Noun, `where`, `without`: `H₁ ∩ Z ⊆ H₂ ∩ Z`.
`follow`: `E⁺_r[H]` grows with H, and `S₀` is fixed. `between along`: A, B and the walks in `G[H₁]` are those of
`G[H₂]` restricted to H₁, so P₁ ⊆ P₂. `between`: the ends are fixed sets (`X₁`, `X₂`) intersected with H, the
representative of a member (the topmost end at or above it) is fixed by G, so the quotient of H₁ is a subgraph (not
necessarily an induced one: *review 11*) of the quotient of H₂, and a simple path in a subgraph is a simple path in
the supergraph; so P₁ ⊆ P₂ and `H₁ ∩ ↓P₁ ⊆ H₂ ∩ ↓P₂`.

**L3 insertion** (rule 5). For a query `s₁ | … | sₖ` and a narrowing n inserted at any position, the answer with n ⊑
the answer without it. *Proof.* `n(σ) ⊑ σ` (L1), then each later step is monotone (L2): induction on the steps
after it. This holds across `follow`: a `where` before a `follow` makes the `follow` start from less.

**L4 idempotence.** `n(n(σ)) = n(σ)` for every narrowing: an intersection with a fixed set is idempotent; for
`between`, a witness path for each member of P lies in `H ∩ ↓P` (its nodes are in P, and each end node's contents
held in H stay), so P computed on `n(σ)` is P again.

**L5 commutation.** Any two of noun, `where` and `without` commute: intersections with fixed sets commute (Lemma F).
`during` and `at` commute with everything by definition (they are the query's window). In the first draft this was
false (review 2: `where a = 1 | where kind = item` kept a failing item as context, the other order did not); with
context no longer held, both orders are `H ∩ Surv_{a=1} ∩ Surv_{kind=item}`. Nouns now commute with `where` too.

**L6 `follow`.** `σ ⊑ follow r (σ) ⊑ (S₀, W)`, and the window is unchanged. It starts from held members only, so on
a narrowed slice it never adds a materialization it did not reach by a relation (review 1: `materializations lead
| follow caused-by*` adds nothing outside lead, where the first draft returned all 147,358 members).

**L7 shape.** Every step maps slices to slices (held members of `S₀`, all in the window, since `S₀` is windowed);
`as` is the only operator whose result is not a slice, and the grammar admits it only last. A query is the
composition of its steps, and every prefix is a query. Bracketing a prefix changes nothing, `(Q) | s = Q | s`,
because a group's `S₀` is its parts' `S₀` (the first draft's claim was false: review 5).

**L8 totality.** Every rendering is defined on every slice (empty included), and an empty section names the step
where its kind was lost.

**L9 drawn marks are monotone.** For `table`, `graph` and the grouped renderings, the mark ids (members, or group
keys) of `as R` on `σ₁ ⊑ σ₂` are a subset of those on σ₂. Measures' values are not monotone, and are not claimed to be.

**L10 the picture is exact.** Every number in `Pic` equals its definition in Section 5 (volumes by brute-force
descent, boundary by enumeration, time and trail by counting).

**L11 reflection is exact.** In `meta (Q)`, each kind's `n` is `|H_k|`; each value's `n` is the number of members of
its scope that its step `where S.A = V` keeps; each next step's `keeps` is what that step keeps or adds; and `meta (Q)
| kinds | where n > 0` names exactly the kinds Q holds *(review 3)*.

**L12 the reference is the definition.** Each step of the interpreter equals a naive evaluation of its set
definition that shares no code with it (`tests/gen.py`): containment by fixpoint iteration, tests by walking each
chain, simple paths by enumeration with the quotient written another way, and paths by **Brzozowski derivatives**
of a separately parsed path expression in a product with the graph (no automaton, no shared parser), which checks
the `{n,m}` construction independently *(review 4, 9)*.

## 9. Worked examples (code-split, read-only)

The fixture is exported from the code-split instance (:8982) read-only: the model as declared, the item index, the
event log (Appendix F.1). All counts are the reference interpreter's on it; the item counts agree with today's live
answers (`all | materialization lead | items | count by state` and so on: 970; 791 = 599 + 3 + 189; 573 = 529 + 1 +
43). "Entries" are event entries (an event as an item folded it).

### 9.1 The owner's example, one click at a time

**`all`** — the user's system code-split. S₀ = H = 147,358 members: 1 system; 105 parts (sensor 25, block 20, flow 14,
valve 13, stock 10, goal 9, controller 9, parameter 4, auxiliary 1); 6 materializations with their schema (25
states, 95 fields, 20 kinds of event); 2,594 items (cell 809, lead 970, module 795, hypothesis 12, question 4,
review 4); 144,512 event entries (37,900 distinct events). 147,357 containment edges and 151,909 relation edges
(Appendix B). Boundary: none (`all` is the start). The picture: the six materializations sized by their entries
(review 106,467, module 25,903, lead 7,108, question 3,618, cell 1,111, hypothesis 305) beside the parts.

**`| materializations lead`** (a click on lead) — X = {materialization lead}. H = H₀ ∩ ↓X = **8,103** held, and the
system as context (a frame, not held): lead, its 6 states (wanted, leased, later, read, dropped, dead), 15 fields, 3 kinds of event
(valued, read, covered), its 970 items (dropped 657, read 310, later 3, the other three states empty) and their
7,108 entries. Cut: everything else (139,254: the 5 other materializations with their 1,624 items and 137,404
entries, the 120 parts and the system). Relations inside: 330 `caused-by` edges among lead's own entries (lead's
other relations all leave it) *(review 6: the first draft said both "none" and 330)*. The boundary, each a click; `adds`
is exactly what the click adds, contents included *(review 6)*:

| cut relation | from (held) | to (not held) | edges | far members | adds (the click) |
|---|---|---|---|---|---|
| `serves` → | lead items | question items | 970 | 4 | 4 items, 3,618 entries |
| `wants` → | lead items | module items | 970 | 795 | 795 items, 25,903 entries |
| `source` → | lead entries | blocks rank, read-module | 6,448 | 2 | 2 blocks |
| `counted-by` → | lead states wanted, read, dropped | stock leads-wanted | 1 | 1 | 1 stock and 3 flows (one click: the relation's step) |
| `counted-by` → | lead states wanted, read, dropped | flows leads-valued, leads-read, leads-dropped | 3 | 3 | (the same click) |
| `takes` ← | state wanted | block read-module | 1 | 1 | 1 block |
| `caused-by` ← | lead entries | entries of question, review and module items | 360 | 360 | 360 entries |

`counted-by` is two bundles (its far kinds differ) and one click; the first draft merged them into one row of 4
*(review 6)*. The other 660 entries' source is ergostat itself, which is not a member of the user's start: `as bars
of events by source` shows it as a value, and `follow source` does not reach it.

**`| where serves = question/web`** (a click on the value question/web in lead's `serves` field writes the scoped form
`where lead.serves = question/web`; on this slice the two are the same, since only lead declares `serves`) — tested:
lead's 970 items. 791 pass (dropped 599, later 3, read 189); 179 fail and go with their 1,939 entries. H =
**5,985**: the same schema (states and fields are untested and stay, `wanted`, `leased`,
`dead` empty), 791 items, 5,169 entries. The boundary's `serves` now reaches 1 question item (question/web) by
791 edges.

**`| where margin = 0.5008`** — tested: the 791 items; 573 pass (dropped 529, later 1, read 43); 218 fail and go
with 1,786 entries. H = **3,981**: 573 items, 3,383 entries, the same schema. Boundary: `serves` 573 edges to 1
question item (question/web; the click adds it with its 1,264 entries), `wants` 573 edges to 573 module items (adds
them with 18,458 entries), `source` 3,375 edges to rank and read-module, `counted-by` 4, `takes` 1, `caused-by` 4
(from 4 entries of question/web in question and review). Inside: 4 `caused-by` edges. Nothing the query said was cut is drawn; everything cut is in the trail's ghost.

**`| as table of items by state min value, mean value, max value`** — draws `γ_{state; min, mean, max value}` of
the 573 items:

| state | min value | mean value | max value |
|---|---|---|---|
| dropped (529) | 0 | 0.000239 | 0.026233 |
| later (1) | 0.000392 | 0.000392 | 0.000392 |
| read (43) | 0 | 0.003852 | 0.136257 |

The slice is unchanged; `as` only draws. Without `as`, the picture already shows the 573 items in three states
with their counts, and the boundary to question/web and the 573 modules.

### 9.2 Which blocks write the items that serve a contested question

```
all | materializations question | where question.state = contested | follow ^serves | materializations lead | follow source
```

| step | held | what it did |
|---|---|---|
| `materializations question` | 3,669: 4 items, 3,618 entries, the schema | question and its contents |
| `where question.state = contested` | 950: 1 item (question/spec), 902 entries, the schema | the 3 answered items go with their entries |
| `follow ^serves` | 1,924: + 78 lead items with 896 entries; lead's states and lead itself are context, not held | the inverse of `serves` from question/spec; lead's other 892 items are not reached |
| `materializations lead` | 974: 78 items, 896 entries | narrows to lead: question goes with its item, entries and schema |
| `follow source` | + 2 blocks: rank, read-module | the writers of those entries that are blocks, exactly |

In one step, as a path: `all | materializations question | where question.state = contested | follow ^serves/contains/source`
adds the same two blocks without holding the lead items (endpoint semantics). `as bars of events by source` on the
first form draws every writer with its exact count: rank 677, ergostat 146, read-module 73; a click on rank or
read-module appends `blocks NAME`, and ergostat (not in the user's start) is drawn as a value only. The boundary of
the final slice: `fills` to 10 valves, `outputs` to 10 flows, `takes` to 2 states, `serves` to question/spec, `wants`
to 78 module items, 9,135 more `source` edges into rank and read-module from entries outside the slice.

### 9.3 What lies between a goal and a materialization

```
all | between goals leads-made and materializations lead along keeps/^counted-by
```
holds 3 members: goal leads-made, stock leads-wanted (the goal keeps it) and state lead.wanted (counted by it), with
materialization lead and the system as context. The walk is exact: `keeps` then the inverse of `counted-by`. (The
first draft held 5, counting the two containers as members.)

```
all | between goals leads-made and materializations lead
```
keeps every member on a simple path: the loop (goal leads-made, controller leads-made, sensor leads-wanted.main,
valves read-module.leads-read, rank.leads-valued, rank.leads-dropped, flows leads-read, leads-valued,
leads-dropped, stock leads-wanted, blocks rank and read-module) and lead with its contents, plus 720 entries of
other materializations' items (review 360, question 180, module 180) that lie on simple paths through `caused-by`
and `source` (their items and materializations are context, not held): 8,835 members, in 0.6 s in the interpreter. No radius chose any of them; each is on a simple path, and the picture says by which relations.

## 10. Exact by default, and what it costs

**Bounds.** There are three, all drawing options, all shown, none feeding a number: `first N` (rows drawn), the
time buckets of the picture and of `series`, and the depth to which the picture opens its containment. A step
never cuts. A count is always over the whole slice.

**Cost per step on the engine's indexes** (Appendix G maps each onto the stores). n is the slice's size, m the
edges touching it, h the containment depth (≤ 4).

| step | on the indexes | time |
|---|---|---|
| noun, `without` | the kind's member list; contents by the containment index (item → entries) | O(\|X\| + contents) |
| `where A op V` | the attribute index (item fields by materialization, field, value; numbers by field and value) | O(log N + matches), and O(failing contents) to remove |
| `during` | the time indexes of the record (events by time, moves by time; readings by range in VictoriaMetrics) | O(log N + timed members in W) |
| `follow r` | adjacency by label (links, sources, causes, the model's relations), product BFS | O((n + m) · \|Q\|) |
| `between` | the same adjacency; Hopcroft–Tarjan | O(n + m) |
| the picture | group counts over the slice | O(n·h + m) |

**When it is too slow.** The record dominates: lead's 970 items hold 7,108 entries, review's 4 hold 106,467. A slice
of 10⁶ entries costs about a second of counting on SQLite. The engine (a) counts index-aligned slices (a
materialization, its states, a time range) from count tables without reading members, (b) materializes entries
only when a step or the picture needs them individually, and (c) when a query runs past the page's budget it
answers **the exact picture of the longest finished prefix**, says which step did not finish and how long it ran,
and offers `budget 30s:` (a prefix of the query, shown, changeable). Never a sample, never a cut count. **A sensor
never reads a prefix** *(review 7)*: a goal's sensor that reads a model query past its budget reads *unknown* (not
measurable now, said on the goal), because the prefix's number is the answer to a different query and must not feed
a control loop. Only a page shows a prefix, labelled as one.

## 11. Open questions

1. **Bitemporal `at`.** Event time is valid time; an event recorded late changes what `at t` meant. Keep
   valid time only (proposed), or add transaction time (`as recorded at`)?
2. **Entries or events.** The record is held as entries (an event inside each item that folded it), so a
   materialization's volume counts entries. Show distinct events beside entries in the picture always, or only when
   they differ?
3. **`between` on large slices** (the reviewer asks that this be decided before adoption). On `all`, simple-path
   membership through event entries brings in entries of other materializations (9.3's 720; `between blocks rank
   and materializations review` holds 110,910). Correct, and the picture bundles it; but should the default walk
   only the model's own relations (parts and schema) and leave the record to `along`? Proposed: yes, with `between
   … through the record` to include it.
4. **A union with different windows.** Rule 8 makes the window one per query, so `(Q₁; Q₂)` shares it. Is a
   comparison of two windows (this week against last) a rendering option (`as … against 7d ago`) rather than a
   union?
5. **Readings as members.** A part's readings are timed members inside it (VictoriaMetrics samples). The picture
   counts them with `count_over_time`; should a reading ever be a member a step keeps one by one, or only counted?

---

## Appendix A. The theory, and how each piece is used

| source | what it gives | used in |
|---|---|---|
| ISO/IEC 39075:2024 (GQL) and Deutsch et al., "Graph Pattern Matching in GQL and SQL/PGQ", SIGMOD 2022 | the property-graph data model; path *restrictors* (WALK, TRAIL, ACYCLIC, SIMPLE) and *selectors* (ANY, ALL SHORTEST) as explicit parts of a query; the warning that WALK needs a selector or endpoint semantics to stay finite | §2 data model; §3.1 endpoint semantics; §3.2 SIMPLE as the default restrictor of `between`, WALK under `along`; no selector is implicit |
| Francis et al., "Cypher: An Evolving Query Language for Property Graphs", SIGMOD 2018 | clause-by-clause semantics as functions over tables of bindings; relationship isomorphism | the style: every step a function, its input and output typed; we use slices, not binding tables, so no step changes shape |
| Rodriguez, "The Gremlin Graph Traversal Machine and Language", DBPL 2015 | traversals as compositions of step functions over traversers; `repeat`/`until` with explicit loop bounds | steps compose as functions (L7); repetition only when written (`*`, `{n,m}`) |
| Brzozowski, "Derivatives of Regular Expressions", JACM 1964 | derivatives of regular expressions | the test oracle for paths (L12), independent of the automaton |
| Mendelzon and Wood, "Finding Regular Simple Paths in Graph Databases", SIAM J. Comput. 1995; Cruz, Mendelzon and Wood 1987 | regular path queries; the product automaton; simple-path RPQ is NP-complete | §3.1 `follow`, `between … along`: product BFS, endpoint and walk semantics, never simple-path RPQs |
| Angles et al., "Foundations of Modern Query Languages for Graph Databases", ACM CSUR 2017 | the standard definitions of RPQs, their evaluation and complexity, and of graph patterns | §3.1 definitions |
| Hopcroft and Tarjan, "Efficient algorithms for graph manipulation", CACM 1973; Diestel, *Graph Theory*, ch. 3 | biconnected components, block-cut trees: a vertex is on a simple u–v path iff it is in a block on the u–v path in the block-cut tree | §3.2 `between` |
| Fortune, Hopcroft and Wyllie, "The directed subgraph homeomorphism problem", TCS 1980 | the two-disjoint-paths problem, so "on a simple path" in a directed graph is NP-complete | §3.2 why `between` is undirected or walk-based |
| Abiteboul, Hull and Vianu, *Foundations of Databases*, 1995; Apt, Blair and Walker 1988 | Datalog, least fixpoints, stratified negation; monotone queries | `↓X` and reachability as least fixpoints; `where … not` is a test of a member's own attributes, never negation over the slice, so every step is monotone (no stratification is needed) |
| Codd 1970; the relational algebra's selection, difference and grouping (γ) | selection, set difference, grouping and aggregation | `where` (selection over members), `without` (difference), `as … by` (γ) |
| Snodgrass and Jensen, *Developing Time-Oriented Database Applications in SQL*, 1999; SQL:2011 temporal | valid time, transaction time, timeslice (as of) | §2 time, `at`, the one window |
| Neo4j Bloom (scene interactions: expand by relationship type and direction; grouped relationships with counts) | how a person explores neighbourhoods: expand one relationship type at a time, see the unexpanded ones as counts | the boundary: cut relations named and counted, each a click to `follow` |
| Tarjan 1975 (union-find) | connected components | the picture's separable parts |

## Appendix B. The metamodel, derived and checked

Every kind and relation below is derived from the stored data (the item index's tables, the event log) or the
spec's declarations (`ergostat/spec/ir.py`: `Stock`, `Flow`, `Goal`, `Block`, `ItemKind`, the compiled roles), and
checked on the code-split fixture (the counts and the largest fan-in and fan-out observed). Nothing is taken from
`query-language-v2.md` Appendix A; where a relation there has no source here, it is not here.

**Kinds and containment.**

| kind | contained by | source | code-split |
|---|---|---|---|
| system | (root) | the model; `spec.chain` | 1 |
| stock, flow, auxiliary, parameter | system | `spec.stocks`, `flows`, `auxiliaries`, `parameters` | 10, 14, 1, 4 |
| sensor, controller, valve | system | the compiled roles (`model.sensors`, `controllers`, `valves`) | 25, 9, 13 |
| block, goal | system | `spec.blocks`, `spec.goals` | 20, 9 |
| materialization | system | `spec.items` (the user's; ergostat's own are a system of their own) | 6 |
| state, field, kind of event | materialization | `ItemKind.states` and the item tables' states; `declared`; `kinds` | 25, 95, 20 |
| item | state (or the materialization, without states) | the item index (`items/NAME`: id, state, first, last, body) | 2,594 |
| event entry | item (or the system) | `item_events` (rid, seq, event id) ∪ `ItemKind.keys_of` on the log | 144,512 (37,900 events) |
| move | item | the item index's `moves` (rid, t, from, to, event, source) | (not in the fixture) |
| reading | part | VictoriaMetrics, the part's series | (not in the fixture) |

Timed kinds: event entry, move, reading.

**Relations** (direction as declared; the inverse is `^name`; "fan" is the largest out / in degree on code-split):

| relation | from → to | source | edges | fan out / in |
|---|---|---|---|---|
| `drains`, `feeds` | flow → stock | `Flow.source`, `Flow.target` | 10, 10 | 1 / 2, 1 / 3 |
| `measures` | sensor → stock, flow, auxiliary | `Sensor.measures` | 25 | 1 / 1 |
| `reads` | controller → sensor | `Controller.reads` | 9 | 1 / 1 |
| `sets` | controller → valve | `Controller.drives` | 10 | 5 / 2 |
| `moves` | valve → flow | `Valve.flow` | 13 | 1 / 1 |
| `acts-for` | controller → goal | the controller named for its goal | 9 | 1 / 1 |
| `fills` | block → controller, valve | the role's `agent` | 22 | 8 / 1 |
| `keeps` | goal → stock, auxiliary | `Goal.of` | 9 | 1 / 1 |
| `outputs` | block → flow, block | `Block.outputs` | 18 | 8 / 1 |
| `takes` | block → state | `Block.takes` (`kind`, `at`) | 6 | 3 / 1 |
| `counted-by` | state (or materialization) → stock, flow | the sensor's `items` (`kind`, `state`, `entering`) | 23 | 3 / 1 |
| an association (`serves`, `wants`, `reads`, `bears_on`, `rates`, `answers`, `leading`, `runner_up`, `due_for`) | item → item | `ItemKind.relations`; instances: the item index's `links` | 970, 970, 809, 809, 809, 12, 4, 4, 4 | 1 / up to 791 (N:1 as declared) |
| `source` | event entry → block | the event's `source` (to the first `/`, when it names a block) | 140,132 | 1 / 127,050 |
| `caused-by` | event entry → event entry | the event's `causedby`, between every entry of each | 7,222 | 5 / 8 |

The fan-outs confirm the declared cardinalities where there are any (every association is N:1: fan-out 1). Sensors
on code-split have no agent, so `fills` reaches controllers and valves only.

`reads` is two relations with one name (controller → sensor, and cell's association): `follow reads` walks both and
the picture says so; `follow cell.reads` is the association alone (the qualified name).

## Appendix C. Invariant 15, rule by rule

| rule | where the design satisfies it | test |
|---|---|---|
| 1 every step returns a slice | §3: every step is `Slice → Slice`; readings are members inside parts, so they come with them | L7 `test_L7_every_step_returns_a_slice`, `test_L7_a_bracketed_prefix_is_the_same_query` |
| 2 every slice renders in every `as` | §6: every rendering is total; an empty section names where its kind was lost | L8 `test_L8_every_rendering_draws_every_slice`, `test_U_every_query_has_a_defined_answer` |
| 3 every name shown is a step | §1 *Built by clicks*: kinds, members, values (scoped), cut relations, next steps each carry their step text; `meta (Q)` gives it as an attribute (`step`) | L11 (each value's `n` is what its scoped step keeps; each next step's `keeps` is what it keeps or adds), L10 (each boundary stub's `adds` is what its click adds), `test_review_3_a_value_click_keeps_its_count` |
| 4 options are page choices | §1: `of`, `by`, measures, `sorted by` offered from `meta (Q)` | L11 |
| 5 narrowing keeps what passes; only `follow` widens | §3 `where`; L1, L3 | `test_L1`, `test_L3`, `test_L2` |
| 6 contents come with a thing; relations by `follow`; cut relations shown; no radius | `↓X` in every step (§3); `follow` from held members only; the boundary (§5); §3.1 | `test_L10` (boundary exact), `test_R_no_radius_in_follow_or_between`, `test_review_1_follow_never_starts_from_context` |
| 7 exact by default | §10: three drawing bounds, all shown; no step cuts | `test_C_no_cap…`, `test_S_…` |
| 8 one window per query | `during` defines `W_q` once, applied at the start to every timed kind | `test_W_one_window_for_every_kind`, `test_W_the_window_is_one_per_query_wherever_written` |
| 9 formal semantics, standard algorithms, an executable reference | §2, §3, §8; Appendix A; the interpreter | `test_L12_steps_equal_their_definitions`, `test_L12_paths_equal_their_derivatives`, `test_L12_bounded_repetition_on_a_chain`, the mutants (F.3) |
| 10 the slice picture is the main output | §5: `Pic` is a defined function with costs; a query without `as` answers it | `test_L10_the_picture_is_exact` |
| 11 a small core; a generated vocabulary | §1: eight words; nouns from the metamodel's kinds, relation names from the labels | `test_U` (an unknown word is a note and the slice unchanged) |
| 12 reflective | §7 | `test_L11_meta_reflects_the_slice_exactly` |

## Appendix D. The audit's findings, and the rule that rules each out

The audit (`shortcuts/AUDIT.md`, 2026-12-16): 33 places where the old engine or v2 answers something other than
what is asked. Each category, the rule here that makes it impossible, and the test.

| cat. | findings | ruled out by | test |
|---|---|---|---|
| **C** caps that cut, with numbers computed from the cut | 1 stays first 50; 2 field rows 500; 3 runs 100; 4 runs kept 200; 5 counts over 200 rows; 8 follow from the first 500; 9 related 200; 10 changes 500; 15 newest 50,000 events; 20 300 cycles; 23 first 50 items; 24 refusal past 50; 26 items 5,000 | §3: no step has a limit; §6: `first N` draws rows and never feeds a number; §10: counts over the whole slice; a slow query answers its exact finished prefix, never a cut | `test_C_no_cap_counts_or_reaches_less_than_all` (3,000 items, 12,000 entries, 1,200 targets) |
| **S** samples | 4, 5, 6 the 20 newest items, 7 lineage over 20, 15, 16 newest 200 events, 25 representative fields from 200, V7 a seeded 200 | §3: every step is a function of the whole slice; `follow` is the whole image of the relation | `test_S_no_sample_drops_an_old_member`, `test_S_follow_is_the_whole_image` |
| **R** radius or hop limit | 16 causes 4 hops, 17 made 4 hops, 19 around, V1 v2's "within two relations", V3 around 2, V4 caused-by 4 hops | §3.1: repetition only when written; endpoint semantics needs no limit; §3.2 `between` replaces any ball | `test_R_no_radius_in_follow_or_between` (a chain of 60) |
| **W** inconsistent windows | 11 moves all-time vs windowed, 12 window for a materialization but not its items, 13 two event sets for one question, 14 writers windowed in part, V5 v2's page window vs written window | §2, §3 `during`: one window per query, applied at the start to every timed kind; items never bounded by it | `test_W_one_window_for_every_kind`, `test_W_the_window_is_one_per_query_wherever_written` |
| **H** heuristics standing in for a definition | 21 hub rule, 22 the default order by state, 25 representative fields, V6 a default `of` | §6: one default order (id), no default `of` (every kind held is drawn); §5 separable parts by connected components | `test_H_no_order_or_input_dependence` |
| **U** undefined or circular | V1 two-relation join, V2 "context" and "closure" | §3: every step a formula; context is defined (`↑H \ H`) and never held, so it cannot act as a member (the first draft's context did: review 1, 2); L12 checks the code against an independent evaluation of each formula | `test_L12_steps_equal_their_definitions` |
| **G** ad hoc graph operations | 18 one shortest path, ties by name; 19 around counting stocks; 20 cycles capped; 21 hand-rolled hubs | §3.1 product construction; §3.2 biconnected components; §5 union-find | `test_G_between_keeps_every_path_not_one_shortest`, `test_G_components_are_connectivity` |

## Appendix E. What we did not take, and why

| from | not taken | why |
|---|---|---|
| today's engine | expand steps that turn parts into rows (`items`, `events`, `writers`, `lineage` as tables) | rule 1: a step never changes shape; here those are nouns or `follow`s on one slice |
| today's engine | per-step limits (`MOST_*`, `SAMPLE`, `KEPT`, `RUNS_LOOKED`, `MADE_HOPS`) | rule 7; Appendix D |
| today's engine | `around NAME within N`, `path` as one shortest path, `connecting` | arbitrary radius; order-dependent; replaced by `follow` with a path expression and `between` (simple paths) |
| today's engine | a page window for some kinds and the whole history for others | rule 8 |
| today's engine | a default rendering chosen by shape and a default item order by state | heuristics (audit H) |
| today's engine | its graph (`modelquery/graph.py`) and its five edge kinds | rebuilt from the spec and the stored data (Appendix B); the relations are named by the declarations they come from |
| v2 | a noun keeps "what joins a member within two relations" | a radius (audit V1); here a noun keeps a thing with its contents, nothing else |
| v2 | `follow` "with its own context … join closure within top" | undefined (V2); here `follow` adds the reached members with their contents: `S₀ ∩ ↓T` |
| v2 | the default `of` by precedence | a heuristic (V6); here a rendering without `of` draws every kind held |
| v2 | its 62-relation table, 38 kinds, its step words (`except`, `and`, `matching`, `around`, `path`, `since`) | unverified; the metamodel here is derived and checked (Appendix B); the words here are justified by the theory: `without` (difference), `between` (paths between two sets) |
| v2 | the trail renderings excepted from the laws by name | here the trail is part of the picture's data, which is exact (L10), and no law has an exception list |
| both | `where` counted "over the page's window, never a written one" | rule 8: one window |

**What we did take, and own** *(review 12)*. The reviewer is right that the first draft brought back v2's idea of
"context" (containers kept so the slice stays rooted) as `↑(Y \ B)` inside the held set, and that this is what
caused review findings 1 and 2. It is now a separate role: `ctx(H) = ↑H \ H` is derived from the held members, drawn
as frames and never held, read, seeded from or counted, so it has no semantics of its own to go wrong. The surface
words `where`, `as … of … by`, `first` and `sorted by` are also shared with today's language; they were kept because
they are the relational algebra's and SQL's words for selection, grouping, order and a drawing bound, not because
today's engine uses them, and their meaning here is the one in §3 and §6.

## Appendix F. The reference interpreter

`/private/tmp/claude-501/s/228137683527/scratchpad/qlang/`: pure Python, no dependencies, about 1,370 lines
(`graph.py` the data model, `rpq.py` path expressions, `core.py` the slice and the steps, `lang.py` the syntax and
the one window, `picture.py` the slice picture's data, `render.py` `as`, `meta.py` reflection, `q.py` a runner).
It is a proof that the semantics hang together, not the engine.

### F.1 The fixture

`tools/export_fixture.py` reads, read-only: the model with `ergostat.model.load` (the spec's declarations, no query
engine code), the item index (`items/*.db` opened `mode=ro`: the item tables, `item_events`, `links`, decoded with
`spec.codec`), and the event log (`events/seg-*.gz`, `head.jsonl`), and folds each event's membership by the
item index's `item_events` together with each materialization's declared key (`ItemKind.keys_of`). It writes
`fixture/code_split.json` (147,358 members, 147,357 containment edges, 151,909 relation edges). Readings and moves are
not exported (the semantics hold them; the fixture does not need them for the examples).

### F.2 Tests and results

Run with `uv run --no-project --with hypothesis --with pytest python -m pytest qlang/tests` from the scratchpad.
**30 tests, all passing** after the review's fixes (runs with fresh seeds, about 20 s each; 200 to 300 generated
graphs and pipelines per property). The generators now give containers and their contents the same attributes (`a`
on blocks, items and entries; `b` on materializations and items; entries named like items and materializations),
scoped tests, every `{n,m}` form, qualified relations, bad regular expressions and unknown words, so the review's
counterexamples are in the generated space *(review 2, 4)*:

| file | tests |
|---|---|
| `tests/test_laws.py` | L1 narrowing, L2 monotonicity, L3 insertion, L4 idempotence, L5 commutation, L6 `follow`, L7 every step a slice and a bracketed prefix the same query, L8 totality, L9 marks, L10 the picture (each stub's `adds` against its click; each time count in its bucket), L11 reflection (each value's and next step's count against its step; `meta (meta (Q))`), L12 differential against independent evaluations (Brzozowski derivatives for paths; a chain test of every `{n,m}` form) |
| `tests/test_audit.py` | C (3,000 items, 12,000 entries, 1,200 targets), S (two), R (a chain of 60), W (two), H (shuffled input, the same answer and row order), U (every generated query answers, unknown names included), G (all paths of a diamond kept; components against brute force) |
| `tests/test_fixture.py` | the three worked examples' counts on code-split (2,594 → 970 → 791 → 573; 78 items, blocks rank and read-module; the 3-member walk), and the review's reproductions: `follow caused-by*`, `contains`, `in`, `serves?` from lead add nothing outside lead; a value's click keeps its count |

Timings on the fixture (pure Python): each example's steps 0.1 to 0.6 s; the picture of `all` (147,358 members)
1.5 s, of `materializations lead` 0.2 s. Generated graphs hold one or two materializations, up to 6 items each with up
to 3 entries, up to 3 blocks and 2 stocks, and up to 14 relation edges of three labels; steps are drawn from every
noun, nine tests, `without`, `during`, four `between` forms and ten path expressions.

### F.3 Mutants

Each mutant breaks one definition the way an audit finding or a review finding did; the suite must fail on each.
All nine are caught (`tests/mutants.py`, run on a copy of the package; output in `tests/mutants.out`):

| mutant | the finding it imitates | caught by |
|---|---|---|
| `where` keeps a failing member's contents | U (contents not defined) | L11, L12 |
| `follow` from the first 2 members only | C, finding 8 | L12 |
| `follow` stops after one hop | R, findings 16, 17 | `test_R…`, L12 |
| `between` keeps one shortest path | G, finding 18 | `test_G…`, L4 |
| `follow` seeds from the context too | review 1 | L12 |
| a test spans kinds (no scope) | review 3 | L12 |
| `r{0,0}` accepts one copy | review 4 | `test_L12_bounded_repetition_on_a_chain` |
| `during` also drops items | W, finding V5 | L12 |
| the picture's time counts the newest 3 | S, finding 15 | L10 |

## Appendix G. Implementation: engine v2

A new package beside `ergostat/modelquery`, which stays until the switch. It reads the same stores; it uses no
`modelquery` code.

### G.1 Module layout

```
ergostat/slicequery/
  meta.py        the metamodel as data: KINDS (containment schema, attributes, timed), RELATIONS (name, signature,
                 inverse, source, cardinality); built from the spec at model load, checked against the stores
  graph.py       a model graph view: parts, schema and their relations from the compiled spec (in memory, small)
  store.py       store access only: the item index (SQLite), the event log and its indexes, VictoriaMetrics
  slice.py       Slice (held member sets per kind as id sets or index ranges, the window); context derived
  steps.py       noun, where, without, follow, between; the window; each the formula of §3
  paths.py       path expressions: parse, Thompson NFA, product BFS; biconnected components
  picture.py     Pic(q): held, volumes, relations, boundary, time, trail, components (§5)
  render.py      as: table, stat, bars, graph, series, dynamics, control, process (§6), as Design Bible shapes
  reflect.py     meta and meta (Q) (§7)
  parse.py       the grammar of §1; completions from meta (Q)
  api.py         one entry: ask(project, text, window, now) -> {picture | drawing, trail, notes, compiled}
```

### G.2 Steps and the picture on the stores

Members are held as **id sets per kind** where small (parts, schema, items), and as **index predicates** where large
(entries, moves, readings: "the entries of these items in W"), materialized only when a later step needs them one
by one. All counts are SQL `count(*)` or `count(distinct …)` over the predicate, never over rows read.

| operation | store | how, exactly |
|---|---|---|
| start, nouns on parts and schema | the compiled spec | in memory |
| noun `materializations M`, `states M.S`, `items` | item index `items/M` (rid, id, state) | `select rid from "items/M" where state in (…)`; volumes by `count(*) group by state` |
| an item's entries (contents) | `item_events (rid, seq, ev)` joined to the event log's index by `ev`; time from `eventquery.db ev(time)` | entries as the predicate `rid in R and time in W`; counted with `count(*)` on `item_events` ⋈ `ev` by `ev_time` |
| `where` on an item field | the item index's field views (`item_fields`: materialization, id, field, value) and `numbers (rid, field, value)`, per materialization (the scope) | `select rid … where field = ? and value op ?`; the failing members of the scope go with their contents |
| `where` on an entry (type, source) | `eventquery.db ev (type, source, time)`, `post (p, v, seq)` | index scans; the same |
| `during` | `ev_time`; `moves.t`; VictoriaMetrics ranges | applied once to every timed predicate |
| `follow` an association | `links (rid, rel, dst)` both ways | product BFS over id sets; one SQL round per BFS level and label |
| `follow source`, `caused-by` | `ev_source_time`; the segments' `.src`, `.cby` indexes | the same |
| `follow` among parts | the spec graph | in memory |
| `between` | the relation graph of S: parts in memory, items by `links`, entries only when held | Hopcroft–Tarjan in memory; entries enter as a single node per item when the item is an end |
| picture: held, volumes | `count(*)` per kind; per container `group by` | |
| picture: boundary | per label and direction: `count(*)` and `count(distinct far)` of edges with one end in H, and `adds` (the far members' contents in S₀ not held, counted as a noun's volume is) | `links`, `ev` by source, the spec |
| picture: time | `count(*) group by bucket(time)` over W | `ev_time`; `count_over_time` for readings |
| `at t` | the fold as of t: `moves` (state as of t), `number_log` (numbers as of t), a re-fold of the held items' entries with `τ ≤ t` for other fields | exact; costs the held items' entries |

### G.3 Differential testing

- **The reference as the oracle.** The interpreter moves into the repository as `tests/slicequery/reference/` (it is
  test code). A generator writes queries from the grammar over a fixture graph (the code-split export, and the
  hypothesis graphs of `qlang/tests/gen.py` written to a throwaway item index and event log), runs both, and compares
  the slices (member ids per kind, the window) and the picture's numbers exactly.
- **One test per audit finding**, asserting the right answer on the store, from the audit's truth column: e.g. finding
  5, `all | as stat of entries` equals `select count(*)` over the window; finding 8, `materializations lead | follow
  wants` reaches the 795 module items; finding 18, `between` keeps all three paths.
- **The laws** (`tests/slicequery/test_laws.py`): L1 to L12 on the engine, with the mutants of F.3.

### G.4 The switch-over

1. **The Query page** answers with the new engine when the query is in the new grammar (a parse decides); the old
   grammar keeps the old engine, and the page offers the rewrite.
2. **`ergostat check --migrate-queries`** rewrites saved panels, dashboards, designs (`lib/designs/*.json`) and goals
   into the new grammar, writing each rewrite and the old text side by side for review; a query it cannot rewrite is
   listed with the reason and keeps the old engine.
3. **Dashboards and saved panels** switch per panel when their query is rewritten; **goals** last (a goal's sensor
   reading a model query), after a day of both engines answering the same goals with equal numbers.
4. **Removal** of `ergostat/modelquery` once no stored query needs it.

### G.5 Phases (each ships alone, the unit suite green)

| phase | builds | ships when |
|---|---|---|
| 1 | `meta.py`, `graph.py`, `store.py`, `slice.py`, `steps.py` (nouns, `where`, `without`, `during`), `parse.py`; the reference in `tests/`; differential tests on the fixture | the laws and the differential tests pass |
| 2 | `paths.py` (`follow`, `between`), the audit tests | every audit finding's test passes |
| 3 | `picture.py`, `api.py`; the Query page answers new-grammar queries with the picture's data, drawn plainly (nested containment with counts, the boundary as named links, the trail) | the owner can try it |
| 4 | `render.py` (the eight renderings as Design Bible shapes), `reflect.py` (`meta`) | `as` and `meta` answer on the Query page |
| 5 | `check --migrate-queries`; dashboards, saved panels, then goals | the migration's list of unrewritten queries is empty or accepted |
| 6 | removal of `ergostat/modelquery` | nothing calls it |

## Appendix H. The review, finding by finding

The review ([query-language-fresh-review.md](query-language-fresh-review.md)) found five must-fixes, five
should-fixes and three notes. What was done:

| # | finding | done |
|---|---|---|
| 1 | `follow` starts from context; `follow r*` returned the whole start | **fixed**: held vs context (§3); `follow` from held members by non-empty walks (§3.1); L6, `test_review_1_…`, mutant |
| 2 | `where` keeps failing members as context; L5 false | **fixed**: `where φ = H ∩ Surv_φ`, the nearest test wins (§3); Lemma F replaces Lemma K; L5 proved and tested on generators that share attributes across containment |
| 3 | a test spans kinds; a value's click does not keep its count | **fixed**: scopes (an item's is its materialization), scoped tests `S.A`, clicks write the scoped form, meta per scope (§2, §3, §7); L11 checks each value's count against its step |
| 4 | `{n,m}` wrong; L12 checked the code against itself | **fixed**: the construction (§3.1), `{n}`, `{n,}`, m < n a note; the oracle is Brzozowski derivatives with its own parser; a chain test of every form; mutant |
| 5 | `as of`, `budget`, `SYSTEM`, qualified relations undefined; crashes; L7 associativity false; unions across graphs | **fixed**: `at`, `budget D:`, `SYSTEM`, `SCOPE.REL` in the grammar (§1); regex and path errors are notes; `meta (meta (Q))` runs; a group's `S₀` is its parts' `S₀`, so `(Q) | s = Q | s` (tested); a group across graphs is their disjoint union |
| 6 | the picture: unbounded W buckets, root in tops, stub click ≠ count, entries double-counted, depth undefined, §9.1 contradictions | **fixed**: W bounded by the record's extent; `top` below the root; each relation's `adds` equals its click (tested); `distinct event` beside entry counts; volumes at every depth, the drawing chooses how deep; §9.1 corrected (330 inside; `counted-by` 3 + 1) |
| 7 | a budget prefix must not feed a sensor | **fixed**: a sensor reads unknown past its budget (§10) |
| 8 | item names depend on state; `id` shadows a field; `kinds` collides | **fixed**: items qualified by materialization; a stored field is read before the generic one; the record's kind of event is `eventkind` |
| 9 | interpreter and design disagree (several containers, `now`, case, missing renderings) | **fixed** except renderings: the graph refuses a second container; `now` defined; `=` exact and ordering numeric only. `series`, `dynamics`, `control` and `process` are still not in the interpreter (they fall back to a table there); L8 is tested for the five it has |
| 10 | a typo empties the slice | **fixed**: an unknown word is a note and changes nothing |
| 11 | `between`: L2's "induced subgraph"; large through hubs; decide open question 3 | wording fixed; the size is stated in §3.2; question 3 is kept open with a proposed answer, for the owner |
| 12 | the clean-sheet claim overstated: context echoes v2 | owned in Appendix E; context is now a derived role, never held |
| 13 | no hidden caps | nothing to do |
