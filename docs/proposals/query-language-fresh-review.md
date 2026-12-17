# Review: query-language-fresh.md and the qlang reference interpreter

> An independent review (2026-12-16) by a reviewer with expertise in graph query languages and PL semantics, given only
> the design, CLAUDE.md and the reference interpreter. Saved as written. The design's response to each must-fix is
> marked *(review N)* in [query-language-fresh.md](query-language-fresh.md); Appendix H there lists each finding and
> what was done.

**Verdict.** The skeleton is sound: a slice as a rooted set plus one window, RPQs evaluated by product BFS, and `between` by block-cut tree are all standard, and the 25 tests pass. But the slice's core operator has a defect the tests cannot see. A slice holds its containers as "context" (the chain above each kept member) but does not mark them as context. Steps that follow then treat context as ordinary members, and that breaks `follow` (it returns the whole start) and `where` (members that failed the test survive it, and L5 is false). The generators are built in a way that never triggers either case. Several further claims are false or unimplemented: the `{n,m}` construction, the `as of` syntax, and two places where a number shown beside a click is not what the click does. L12 ("the reference is the definition") partly checks the code against itself. My recommendation is not to adopt the design until findings 1–3 are fixed and the generators are widened to cover them.

---

### Must-fix

**1. `follow` starts from context, so any path that accepts the empty walk, or walks containment, returns the whole start.**
*Where:* §3 `follow` (`T = E_r[S]`), core.py:111–118.
*What is wrong:* S includes the root system, which is held only as context. A path that accepts the empty walk (`r*`, `r?`, `r{0,…}`) makes every member of S an endpoint, the root included. `keep(S₀; T, ∅)` then brings the root's contents, which is everything. `follow contains` and `follow in` do the same: they reach the root's children, or an item's state, and bring all of its contents.
*Reproduction (fixture):*
```
all | materializations lead                         -> 8,104
all | materializations lead | follow caused-by*     -> 147,358 (the whole start)
all | materializations lead | follow contains       -> 147,358
all | materializations lead | items | follow in     -> 147,358
all | materializations hypothesis | follow serves?  -> 147,358
```
`test_R_no_radius…` (`items x59 | follow caused-by*` gives 60 items) passes regardless, because every item sits under `sys`. The test proves nothing.
*Fix:* give the slice a held/context distinction: a two-colour slice, or `S` plus `C ⊆ ↑S`. Start `follow` only from held members, and let context never seed contents. Taking `T \ S` alone is not enough, because `contains` from the root still reaches everything. Add a test that `follow r*` on a narrowed slice does not add an unrelated materialization.

**2. `where` keeps members that fail, and L5 is false.**
*Where:* §3 `where` (`keep(S; (ρ\F) ∪ P, F)`), §8 L5's proof, core.py:86–92.
*What is wrong:* a failing member x that contains a passing member y is kept as y's context. A later step that removes y leaves x in the slice as an ordinary member, because the slice does not record that x was context. So "removes what fails" does not hold, and order matters. The L5 proof ("survival depends only on its own chain to the root") ignores that survival as context depends on descendants.
*Counterexample:* sys ⊃ m ⊃ item x (a=0) ⊃ event y (a=1).
```
all | where a = 1 | where kind = item   -> {sys, m, x}   (x fails a = 1, yet is held)
all | where kind = item | where a = 1   -> {sys, m}
```
The same happens with `where a = 1 | without events`. The design itself makes `name`, `id` and `kind` attributes of every kind, so this is reachable from §2 alone. The generator never gives a container and its contents the same attribute (gen.py: items have `a`, `b`; events have `time`, `type`), so the bug cannot show up in tests.
*A related contradiction:* "a member that passes is kept with its contents" is false whenever the contents are also tested. `all | where name = lead` returns `{lead, system}`, without its states, items or entries.
*Fix:* define `where φ = keep(S; ρ, F)`, i.e. remove failing members with their contents and nothing else. P then has no role. Idempotence, monotonicity and commutation become trivial, and the prose becomes true. If a passing member under a failing one must survive, that needs the held/context distinction from finding 1.

**3. The tested set spans kinds, so a value's click does not do what its count says.**
*Where:* §3 "Why `where` reads this way", §7's value `step`, Appendix C rule 3 ("each value's n is what its step keeps").
*What is wrong:* a test applies to every kind that has the named attribute. On code-split, `type` is shared by blocks, fields and events, and `value` by items and parameters. `item` is a single kind, so α(item) is the union of all six materializations' fields, with conflicting types (e.g. `value`).
*Reproduction:*
- `all | where type = read` drops all 20 blocks and all 95 fields.
- `all | where value > 0.1` drops 2 of the 4 parameters.
- `all | where serves = question/web` drops every item of the five other materializations (791 items left), although the prose says untested members stay.
- meta shows `item.state=read n=310`, but its step `where state = read` keeps 3,140 members and would also test every other kind that has `state`.

Appendix C's rule-3 claim is false. L11 checks only the per-kind count.
*Fix:* make item kinds per materialization (α typed per materialization), and let a value's step be scoped to its kind, e.g. `where item.state = read`, or a test that applies only to the members of one named kind. State in the grammar how a test is scoped.

**4. The `{n,m}` construction is wrong, and L12 cannot catch it.**
*Where:* rpq.py:106–132; §1's PATH.
*What is wrong:*
- `r{0,0}` accepts `{ε, r}`. `n = max(lo, hi or lo, 1)` always builds one copy, and the accept edge `k+1 >= lo` fires for it. On the graph p→q→s, `follow r{0,0}` from p reaches q.
- `r{3,1}` silently means `r{3}`, where it should be empty or an error.
- `r{2}` raises `PathError` (the token pattern requires a comma), so the query refuses.

L12's naive evaluator calls the same `rpq.parse`, `closure` and `step_edges`, so the automaton is never checked independently.
*Fix:* build the bounded repetition properly (lo required copies, then hi−lo optional ones, with no copy when hi = 0). Reject or normalise hi < lo with a note, and accept `{n}`. Check paths against a separate brute-force evaluator, e.g. enumerating words up to the graph's size.

**5. Syntax that is used but not defined, and queries that refuse or crash.**
- `as of t` (§2, G.2) is not in the grammar and collides with `as R of NOUN`: `all | as of 5` parses as a rendering called "of". `budget 30s` (§10) and the `SYSTEM` start (§1) are not in the grammar either, and the interpreter raises `QueryError` on `code | stocks`. Qualified relation names (`follow cell.reads`, Appendix B) are not in PATH; the interpreter treats them as unknown and reaches nothing.
- Refusals and crashes: `meta (meta (all))` → `KeyError 'word:where'` (meta.py:27 reads `inner` members in g). `where name ~ (` → `re.error`. `follow r{2}` → `PathError`. §4's "there is no query that refuses" is overstated.
- L7's "associative, every prefix is a query" is false. `(Q)` changes S₀, so `all | materializations lead | follow wants` reaches 1,765 items, while `(all | materializations lead) | follow wants` reaches 970.
- `(all; meta (all))` silently unions members of two different graphs (384,708 members, kinds unresolved).
- *Fix:* define `as of`, `budget`, `SYSTEM` and qualified relations in the grammar. Define S₀ for `(Q)` and `meta` (I suggest the S₀ of the parts, not their answers). Forbid unions across graphs, or define them. Turn regex and path errors into notes.

### Should-fix

**6. The picture (§5) is not fully or exactly defined.**
- **Time:** "b equal buckets of W" is undefined when W is unbounded, which is the default. The interpreter uses the min and max of the held times, so two slices' strips are on different axes. L10 checks only the sum, not where each count falls.
- **`top(n)`:** the interpreter includes the root in `depth_one`, so every bundle's top is a set like `{lead, system}`. L10 does not check bundle keys.
- **The boundary's click is not what the stub counts.** A stub is bundled by `(l, dir, κ(near), top(near), κ(far))`, but its step `follow l` runs from the whole slice: every bundle of l, and every relation sharing the name (`reads`). It also brings contents, which the stub does not count. Rule 3 needs the step to equal what is shown, e.g. a scoped `follow` from the near set.
- **Entries:** "relations" and the time strip count entries, so an event folded into k items counts k times. `caused-by` is a cross product between all entries of the two events (7,222 edges). The numbers are exact by their definition, but not of the events a person means.
- The containment "depth" bound (§10) has no definition or default.
- §9.1 says "Relations inside: none", then "Inside: 330 `caused-by` edges". The interpreter gives 330.
- The §9.1 boundary table merges the stock and flow far kinds of `counted-by` into one row of 4, contradicting its own bundle key. The interpreter gives two rows, 3 and 1.

**7. A budget cut is a cut.** §10(c) answers with "the exact picture of the longest finished prefix". That is the answer to a different query. A dashboard is told, but a goal's sensor reading a number would feed the prefix's number into a control loop. A sensor must get "unknown" past the budget.

**8. Item names depend on state.** An item's container is its state, so its qualified name (`lead.read.x`) changes when the item moves. Click-built steps such as `items read.x` then quietly select nothing. Item identity should not depend on mutable containment; qualify by materialization and id. The generic `id` also shadows an item field named `id`, and `kinds` names both the "kind of event" kind and meta's kinds.

**9. The interpreter and the design disagree, and L8/L12 claims are overstated.**
- graph.py's docstring and data structures allow several containers ("an event has one container per item"), and `picture.tops` returns sets. The design and Lemma K require a forest. The fixture has 0 members with several containers, so nothing is wrong today, but the code is not the definition.
- L12's check of the quotient for `between` reimplements `r(y)` identically, so it checks the code against itself.
- `series`, `dynamics`, `control` and `process` are not implemented; they fall back to a table. L8 is claimed for every rendering and tested for four.
- `now` is undefined in the design; the interpreter uses the latest time in the data, not the clock.
- Text `=` is case-insensitive (`compare` lowercases), contrary to "values are read as written". Ordering across text and numbers is lexicographic and undefined in the design.

**10. A typo empties the slice.** `all | wher a = 1` parses as an empty noun "wher" with names `[a, =, 1]` and returns ∅. An unknown word should be a note with the slice unchanged. Only an unknown name after a known noun should give an empty kind.

### Notes

**11. `between`.**
- The block-cut-tree theorem is correctly stated and applied. The two virtual endpoint nodes are a sound reduction, and the iterative Hopcroft–Tarjan is correct for simple graphs.
- I could not break L2 or L4 for `between`; both hold.
- L2's proof wrongly says the quotient of S₁ is an *induced* subgraph of that of S₂. It is only a subgraph, which is all the proof needs.
- Contracting each end with its contents to one node is not a standard construction, and its interaction with `keep` is a design choice worth stating. Every member on a path brings its contents, so through the record's hubs results grow very large: `between blocks rank and materializations review` returns 110,910 members, and §9.3 brings in 720 entries from other materializations.
- Open question 3 should be decided before adoption, not after.

**12. The "clean sheet" claim.**
- Judged from the design alone, the claim is overstated. It keeps the surface words `where`, `as … of … by`, `first` and `sorted by`.
- More importantly, it brings back v2's "context" (audit V2) as `↑(Y \ B)`. That concept is now defined, but it causes findings 1 and 2. The design should own this, and either give context a separate role or drop it.

**13. Exactness elsewhere is good.** I found no hidden caps, samples or radii in the steps or the picture. `first N` and the bucket count are the only bounds, and both are drawing options. p50/p90 use nearest rank, as stated.

---

The probe scripts are in `/private/tmp/claude-501/s/228137683527/scratchpad/review/` (p1.py to p7.py). Nothing under `qlang/` or in the repository was changed.
