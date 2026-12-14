# modelling2: inferring materializations from a raw event record

> **Status: PROPOSAL, 2026-12-02.** The design the owner and the coordinator talked through on 2026-12-01/02, after
> modelling2's first version (SPEC §12e2, docs/MODELLING2.md) and an independent review of its inference
> (ergostat/numbers/projinfer). Nothing here is built. It replaces the inference core, not the template's shape: the
> loops, the judge, the bounded first read and the `ergostat.field` / `ergostat.key` / `ergostat.candidate`
> materializations stay. Every step is scored on the benchmark in research/materialization-inference/bench before it is kept.

## 1. The problem

Ergostat's record is a stream of events. A **materialization** folds events into items: it says which events are about
which object, what the object's key is, what states it goes through, which of its fields are attributes. The job is
to go from the raw record to **a set of materializations that may overlap** (one event can be about an order, a courier
and a vehicle at once), with programs only, fast, and keep improving them as events arrive.

Three things make it hard, and the design takes each as a rule:

- **Field names mean nothing.** A field called `id` on one event and `flag` on another may hold the same thing; a
  field called `name` may be a key on one event type and free text on another; upstream systems rename fields. So
  the method works from **values only**. Names are opaque labels, used at the end to name what was found. The test:
  replace every field name (and event type) with a hash, and the result must not change. The benchmark runs every
  case both ways.
- **The key is not given.** Some objects have one field that identifies them; some need two or three together (a
  ticket is `(org, number)` when numbers restart in each org); some ids are only inside a text field.
- **Values may be inside strings.** `"Job 4f2a1c started on w-3"` holds a job id and a worker. Such strings are
  parsed into **derived fields** by template mining (the Drain algorithm: a streaming log parser that learns
  templates like `Job <*> started on <*>`), and the derived fields go through everything below like any other.

## 2. What is learned about each field, from its values

Each field (and derived field) of each kind of event is a column. From its values, updated with every batch of new
events, ergostat keeps:

| What | How | What it tells |
|---|---|---|
| **Domain** | a small sketch of the set of values (MinHash/KMV, a few KB) | which fields hold the same kind of thing: two fields whose value sets contain each other beyond chance are one **domain**. This is ergostat's own index of meaning, built from values. |
| **Shape** | length, character classes, fixed prefixes, numeric or not, distinct count (HyperLogLog) | an id from a status from a timestamp from free text |
| **Behaviour over time** | for each value: first seen, last seen, how many events, the gaps between them | an object id appears for a while and stops; a reading recurs on a beat; a constant never changes |
| **Dependencies** | which fields' values are fixed once this field's value is fixed | a key determines its object's attributes |

**Keys.**
- *Single-field keys*: a domain whose values behave like object ids (bounded lifetime, several events each, not one
  per event, not always the same).
- *Composite keys*: combinations of fields whose joint values are unique per object, found level by level (pairs,
  then triples, at most 3 or 4 fields), the way HyUCC searches for unique column combinations. The search prunes
  first: constants, per-event unique values and free text are never key parts, and a combination is tried only if no
  smaller part of it already works. *Example:* in the `composite2` case neither `org` nor `number` is unique, but
  `(org, number)` is, and the events grouped by it each follow one ticket lifecycle.
- *Joins*: two kinds of event are about one object when the key domain of one is contained in the other's (an
  **inclusion dependency**), checked first on sketches, then exactly. *Example (the owner's flags):* `flag.created`
  carries the flag in a field we see as `f3a91c2`, `flag.done` in `f8820de`; their values are contained in each
  other (every done flag was created), there is one event per flag per kind, and created always comes first. So they
  are one object, whatever the fields are called and however few other fields the two events share.
- *Chance tests*: every "these overlap" or "this determines that" is compared with what random values of the same
  sizes would give (for overlap, the hypergeometric expectation), with a correction for testing many pairs at once
  (Benjamini-Hochberg). No fixed "30% overlap" cut-offs.

## 3. The score: Bayesian

Each candidate **set of materializations** gets a posterior probability given the events seen:

- **Prior: simplicity.** Fewer materializations, fewer states, shorter keys start more likely. This is description
  length: the bits needed to write the materializations down.
- **Likelihood: prediction of events it has not seen.** Given an object and its state, how well does the candidate
  predict the object's next event: its type, roughly when, and the values of its attributes (which it should already
  know)? Scored on events after the ones it was fitted on (section 5). A good materialization predicts well; a per-event
  key predicts nothing; two objects merged under one key predict a jumbled lifecycle; one object split in two
  predicts the second half of each lifecycle badly.
- **Posterior** = prior × likelihood, updated as each window of events arrives. Yesterday's posterior is today's
  prior, so it is incremental by nature.

**Hard constraints** (a candidate that breaks them is out, whatever its posterior):
- *Conservation*: at every moment, objects born = objects finished + objects in progress. A broken key or a split
  object breaks this balance.
- *Invariants*: one birth per object, no move out of a finished state, events of an object in time order.

**Signals shown, not optimised**: stability (the same keys inferred from this week and last), how well stocks and
flows built on it fit the readings, and the owner's own actions (materializations kept, reverted, given goals or pages).

## 4. The search: a particle filter

Keeping every possible set of materializations in play is impossible, so ergostat keeps a small population of candidates
and lets the evidence weigh them: a **particle filter**.

- **Particles** are candidates: shadow materializations that fold live events in the background. Nothing depends on them,
  so they can change as often as the evidence says.
- **Weights** are their posteriors.
- **Moves** make new candidates from old ones, each small and quick:

| Move | Example |
|---|---|
| try a domain as a key | "the values in `f3a91c2` are flags" |
| try a composite key | `(org, number)` |
| merge two kinds of event into one object | `flag.created` + `flag.done` |
| split one kind of event by a field | an `alert` event split by alert name, when each name has its own lifecycle |
| link a child to a parent (1:N) | a CI run's steps to the run |
| parse a string field into a template | `Job <*> started on <*>` |
| drop a materialization | it predicts nothing its parent doesn't |

- **Resampling** keeps the strong candidates and retires the weak; a move that lowers the posterior is undone.

## 5. Rolling windows

- **Counts and sketches build up over all time**, incrementally, with each batch of events. They never rescan the
  record. The first read is still bounded (the newest N events), then a cursor.
- **Scoring is windowed, on purely-future events.** Fit on everything up to time T, score on T to T + 30 min, slide.
  The test window never overlaps the data the candidate was fitted on.
- **Censoring.** An hour cannot show a flag that lives for days. Objects whose first or last event lies near a
  window's edge are marked censored: they count as evidence for the key and the order of events, never as evidence
  that an object starts or finishes there.
- **Sampling is by object, not by recent events.** Where a sample is needed, ergostat keeps every event of a hashed
  subset of values (any field), so each sampled object's whole lifecycle is there, rare kinds of event included.

## 6. Promotion and self-healing

Shadow candidates change freely. **Written materializations change rarely**, because items, history, goals and pages
depend on them.

**Promotion is a sequential test.** A candidate replaces what is written when the evidence ratio (the Bayes factor)
between them passes a bar, accumulated window by window (Wald's sequential probability ratio test). The bar depends
on what the change would cost:

| Change | Kind | Bar, and how it is done |
|---|---|---|
| add an event type, field or state to a materialization | additive: old items stay valid | low; written soon after it is proven |
| a field renamed upstream | additive, with a mapping | low; found by values (below) |
| a new materialization | additive | low |
| a different key, a split, a merge, a state removed | breaking: items' identity or history changes | high; written as a new version beside the old one, the old one retired later. Held for the owner unless `accept: all`, and never while a goal or page reads the old shape without a mapping |

*Example, a renamed field:* upstream renames `owner` to `assignee`. The written `flag` materialization's prediction score
drops (its attribute is suddenly missing), and a new field appears whose values are the same domain as the old one's.
The cheapest repair, "map the new field to the old attribute", restores the score; it is additive, so it is written
at once. Names played no part: the match is by values.

**Healing is a control loop on each written materialization:**
- *Sensor*: its predictive score on the latest window, plus conservation and invariants.
- *Detection*: Bayesian online change-point detection on that score, so a real shift is told from noise.
- *Repair*: the cheapest compatible move first (add the new event type; map the renamed field). Only if that does
  not restore the score do the shadow candidates compete for a breaking change, under the high bar.

## 7. As ergostat loops

The template keeps its shape; the parts become:

**Materializations** (the template's own):
- `ergostat.field`: each field and derived field, with its domain, shape, behaviour and the probability that it is
  an identifier.
- `ergostat.key`: each key tried (single or composite), with its evidence and chance test.
- `ergostat.candidate`: each candidate materialization, with its posterior, its score on each window, and its state
  (`shadow → leading → promoted → written`, `drifting`, `retired`). Shown **dashed until confident**, as discovery
  findings are.

**Stocks**: fields with new evidence; moves waiting to be tried; candidates by state; unexplained share (events no
candidate predicts well, in bits per event); violations; written materializations drifting.

**Goals**: unexplained bits per event falling toward a floor; no written materialization drifting for longer than a few
windows; violations at 0.

**Blocks**, each a program: the profiler (sketches and counts per batch), the template miner, the key searcher, the
mover (proposes moves), the scorer (windows), the promoter (the sequential test), the healer (change points and
repairs), and ergostat's judge, which writes under `accept:`.

**AI, later, only as a proposer of moves**: it may suggest a move the programs would not think of, and its move is
judged by the same score. It never writes a materialization on its own.

## 8. Evaluation

Every step is scored on **research/materialization-inference/bench** (its README says how to run it):
- **Synthetic cases with answer keys**: single, composite2, composite3, numeric, longlife, shared (1:N and a shared
  id space), overlap, logtext, and a mix of all of them; and two real records, aws-sim and ergostat's own.
- **Two suites**: `tuning` (seed 101, aws-sim seed 6) to tune on, and `heldout` (seed 202, aws-sim seed 11, the dev
  record) to score only.
- **Two conditions**: with names and **name-blind** (every field name, type and source hashed).
- **Two splits**: the whole record, and a time split (infer on the first 60%, score the last 40%).

**The baseline (today's modelling2, small sizes, 2026-12-02):**

| case | with names | name-blind |
|---|---|---|
| single | perfect | perfect |
| composite2, composite3 | not found (composite3 keyed by a constant) | same |
| numeric | found, recall 0.69 | not found (it joins numbers by field name) |
| longlife | long-lived objects lost or merged | sessions perfect, long-lived still lost |
| shared | runs missed, steps keyed by a constant | 4 of 5 keyed right |
| overlap | 1 of 4 types keyed right | same |
| logtext | nothing | nothing |
| aws-sim | 58–75% of kinds, event F1 0.62–0.74 | about the same |
| dev record | almost nothing (skips ergostat's own events) | 4–6 of 16 kinds |

**What must improve first**, in order: composite keys, numeric ids under different fields (name-blind), ids in text,
long lifecycles, overlap. The bar for "better" is the held-out suite, name-blind, time split.

## 9. Build order

Each step is small, lands behind modelling2's existing template, and is kept only if the bench improves on the
held-out suite without getting worse elsewhere.

1. **Value profiles and domains.** Sketches per field; domains by containment with a chance test; drop every use of
   field names in the inference. *Expected on the bench:* numeric found name-blind; with-names and name-blind scores
   converge.
2. **Object-based sampling and censoring.** *Expected:* longlife found; shared's runs found.
3. **Composite keys,** level-wise with pruning. *Expected:* composite2 and composite3 found. *Built 2026-12-02*
   (`projinfer/keys.py`): both found, keyed right, under both conditions and both splits, tuning and held-out.
4. **Joins as inclusion dependencies, with overlap allowed** (an event about several objects). *Expected:* overlap,
   shared's 1:N. *Built 2026-12-02* (`projinfer/joins.py`): overlap's four kinds found and keyed right, F1 0.99 to
   1.00 on held-out under both conditions and both splits (0.42 to 0.84 before); shared's run and rollout apart (a
   relation), F1 1.00. aws-sim's event precision slightly lower on some seeds (a spurious materialization of Kubernetes
   events about deployments, now kept apart from those about replica sets).
5. **The score:** prior and windowed predictive likelihood, with conservation and invariants as constraints;
   candidates compared by it instead of thresholds. *Built 2026-12-02* (`projinfer/score.py`): a prequential code,
   fitted on the first half of the events' time and scored on five windows after it (which object and when, its kind
   given its state, its values given the object, an event not taken raw), a description-length prior, and the
   constraints held against the candidate's own fit. The validator now scores each variant on held-out time, chooses
   the one of fewest bits (a new variant: states read from the kinds instead of a state field), counts merges, records
   the candidate's confidence (its posterior against its variants and the null), and rejects a candidate taking another
   one's events with its keys. On the bench (each dataset alone, the hash seed fixed) held-out kinds, keys and event F1
   are unchanged, states +4 and finished states -4; tuning F1 +0.001 (aws-6 +0.02). Measured and not kept: rejecting
   a candidate no better than the null (accounts, subscriptions turned away: -11 kinds), a class's key chosen by the
   score (keys right 73 -> 67), a family split from its lifecycle by the score (a rollout merged into its run: the
   score cannot tell one object from the next named by its id) and a state field chosen by it (-1 kind, -4 finished);
   these stay with the tests against chance. The score's weakness: an object whose events say little beyond its id
   (an account transfers name at random) compresses no better than leaving its events unexplained.
   *5b, 2026-12-02: evidence of object-ness* (`score.evidence`, `score.objectness`): a bounded life, kinds of event in
   a consistent order, conservation, attributes the id determines and stability over four windows, each against the
   same events' objects shuffled, combined with the prediction into one log-odds (weights fitted on tuning data only:
   the evidence terms by which of a class's fields is a true key, the rest by which candidates are true kinds). Its
   confidence is recorded on each candidate. Calibration: at 0.9 or more, 91% true kinds on tuning and on held-out;
   under 0.5, 83% and 79%: weak, because the bench's false candidates are mostly real objects its answer key lacks
   (Kubernetes replica sets) and its weakest true kinds live as long as the record (couriers). Of a class's key fields,
   the one of most evidence is a true key in 156 of 170 contested tuning classes (the most values: 112), but 47 of 65
   held-out (45). Retried one at a time: rejecting under 0.5 (tuning -2/-9 kinds: couriers), a family split by its own
   evidence (-1 kind, states -2 to -4), the state field by the score with a conservation guard (-1 kind, -3 states):
   none kept. A class's key by the evidence: tuning keys +3/+4 a suite, F1 unchanged or better, but held-out mix-202
   blind lost a kind (overlap's vehicle merged into its courier) and 3 states: built, off (`infer.KEY_EVIDENCE`).
6. **Particles and moves:** shadow candidates folding live events, resampled by posterior.
7. **Promotion by sequential test**, with the change-kind bars; versions beside old ones for breaking changes.
8. **Template mining** for strings. *Expected:* logtext. *Built 2026-12-02* (`projinfer/templates.py`): Drain-style,
   streaming, standard library. Each string field's values are mined into templates as they are folded (whitespace
   tokens, a token with a digit a parameter at once, grouped by length and first token, joined to the most alike
   template at 0.4 or more); a field is message-like from its values only (50 values or more, nine in ten of 3 to 40
   tokens, many distinct values, five or more to a template, a parameter somewhere); past 50 templates it is free text
   and its mining stops (bounded: 64 fields, 50 templates, 256 distinct values counted a field; kept in infer.db's meta).
   A message-like field `F` gives derived fields: `F~tpl` (its template, a discriminator) and `F~tplK.J` (token J of
   template K, an id inside the message), profiled, sampled, keyed and joined like any field (a slot's values are
   handles when they recur in the value index, since each template says an id once). The materialization language says
   them with what it has, no new function: `F.split()[J].strip(...)` for a token, each constant token and the length
   for a template. A class's key is an id inside its message only when none of its own fields passes (`infer.
   DERIVED_SECOND`: a Kubernetes Event about a ReplicaSet saying "Created pod: X" stays the ReplicaSet's). On the bench
   (small, the aws key of every kind): logtext found under both conditions and both splits, tuning and held-out (jobs
   right; users found but their logouts keyed by a random host); held-out types 100 -> 105 blind, 87 -> 93 names, keys
   +4 each, event F1 0.741 -> 0.814 and 0.732 -> 0.803. Worse: aws-11 names (event F1 -0.02: its pods' materialization
   takes other events), aws-8 blind all (a ReplicaSet lost, -1 kind).
   *8b, 2026-12-02: objects reporting a status on a beat* (`infer.status_stats`, `reports_status`, `SAME_NAMES`). On
   aws-sim the autoscalers post a status every minute (most of its events about objects) and were taken for readings.
   From the values only: a periodic class is an object's status, not a metric series, when a field is fixed within each
   object with two values or more across them (an attribute beside its names) and a whole number or word changes within
   three objects in ten or more, each value held for two events or more on average (a status); a metric series' fields
   are its key and measurements new at every reading. And a name too coarse (an autoscaler and its deployment both
   called `web`) gives way to an equivalent name of its own (its uid) before a key of several fields cuts each object
   at its replica count. A validated candidate not yet proposed whose newest draft under its family and key holds none
   of its kinds of event is drafted again (`modelling2.REDRAFT`: else the autoscaler keyed by its name in an early
   search kept the pods' later draft out). Bench (small, each dataset alone, PYTHONHASHSEED=0, main -> this): tuning
   types 94 -> 97 of 104, keys 79 -> 82, F1 0.893 -> 0.958 (aws-6 0.44 -> 0.96), states +2, finished +2; extra
   (103, 104, aws-7, aws-8) types +3/+2, keys +5/+2, F1 0.891 -> 0.950 blind, 0.893 -> 0.923 names; extra2 types
   unchanged, keys +2/+0, F1 +0.005; held-out (run at the end) blind keys 87 -> 89, F1 0.814 -> 0.889, states +1;
   names types 93 -> 95, keys 76 -> 78, F1 0.803 -> 0.804, states -1. Worse: aws-11 blind all -1 kind (its
   Deployments merged with their Events, F1 0.80 -> 0.49), aws-11 names time states -1 (helpdesk). Where the store's
   sample holds no autoscaler (four objects of ~1,450 events each, sampled by hash: aws-8 and aws-9 names, aws-11),
   nothing changes. Measured and not kept: the redraft on any change of the draft's kinds (held-out states -3/-5,
   mix-202 time).
9. **Healing:** change-point detection and the cheapest compatible repair. *Built 2026-12-02* (`projinfer/heal.py`;
   `modelling2.heal_all`, run by the drift checker every minute). Each written materialization is re-scored on the newest
   window of the sample (fitness; each field still carried by the kinds of event reading it; events naming its objects
   by value in a family that did not when it was written, the orphans; objects born mid-life, by a kind no object was
   born by when written), one score, its level its score on the sample it was written on; a one-sided CUSUM finds a
   drop (slack 0.05, alarm 0.15). Drifting, the cheapest repair that restores the score on the window is proposed
   through the judge (evidence `drift:ergostat.candidate/ITEM`): additive in place (a new family keyed by the field
   naming its objects; a field gone and a new one holding its values, by containment and shape, read `(old or new)`;
   a state's new values), several together tried as one; only then breaking (a key whose format changed: read
   lower-cased with its separators dropped) as a new version `NAME-v2` beside the old, the old one's candidate retired
   once it is written. A breaking change is the owner's (`judge.owners`) while a stock, flow, auxiliary, goal,
   dashboard or page reads the old one (`modelling2.dependents`), and under any policy short of `accept: all`.
   Recorded on the candidate: `drifting` (score and parts), `healed` (what, kind, why, the score before and with it),
   `written` again. Hysteresis: two windows at its level to be healthy again, three windows before another repair,
   never a repair undone. No repair for two windows: drafted again in shadow, a new key a new version.
   On the bench (`bench/heal.py`: `gen.py --drift` changes the record halfway: a field renamed, the key's field renamed,
   a new kind of event about the objects, the key's format; materializations inferred on the first 40% of the record and
   written, then 24 windows to the end, every repair written as `accept: all` writes it; tuning seeds 101, 103-105,
   held-out 202 run once at the end, five cases each): see the bench README for the tables. Every additive drift was
   repaired additively (nothing breaking), in the window of the change or the next; the key-format drift was repaired
   breaking (objects cut in two: 26% and 29% of them, then none); no drift, no repair. Not repaired: a new kind of
   event about objects of a key of several fields (composite2; orphans are found by whole key values), a renamed
   attribute no event carries after the change (longlife's subscriptions are created before it), a key whose format
   changed in short lives (overlap's orders: no object is cut, nothing to repair); integer keys have one format.
10. **The medium and large sizes** of the bench (up to 1M events), for speed: a batch of 1,000 events should cost well
    under a second.

Steps 1–4 fix what the review found wrong with today's inference; 5–7 make it Bayesian and incremental; 8–9 widen
it. The owner can use modelling2 throughout: each step changes what it finds, not how it is used.

## 10. Open questions for the owner

1. **Libraries as an optional extra.** The runtime is standard-library only. Two libraries would save work:
   Desbordante (key and dependency discovery: HyUCC, HyFD, inclusion dependencies; C++ with Python bindings) and
   Drain3 (template mining). They would be an optional extra, `ergostat[infer]`, like `ergostat[discover]`, with a
   plain-Python fallback that is slower. Or write the few algorithms we need ourselves and depend on nothing.
   (Which HyUCC library did you find?)
2. **How cautious breaking changes should be under `accept: all`.** The design writes a breaking change as a new
   version beside the old one and retires the old one later. Should `accept: all` do that by itself, or should a
   breaking change always wait for you, even under `all`?
3. **Ergostat's own events.** Today modelling2 skips ergostat's own events (its materializations are built in). Should
   inference also look at them, as a check that it rediscovers ergostat's built-in materializations? It would be a good
   live test, but it would draft materializations you already have, which would be turned away as duplicates.
