# Associations: entities, the links between them, and the aggregates over them

Status: proposal, 2026-12-02. The owner's direction of 2026-12-02, written down with worked examples. Nothing here is
built. Its page is [story 9](../stories/09-how-do-my-kinds-of-things-relate.md): the entity-relationship diagram of a
model's materializations.

## 1. The direction, in brief

Ergostat already has the parts of a database; this says which part is which, so that modelling, the model query and
the page all treat them the same way.

- **Events are facts.** Immutable, append-only, never edited (invariant 10). The record is the lake, or in a warehouse's
  words the fact table.
- **Materializations are entities.** One materialization per kind of thing that has its own identity and its own lifecycle. Each
  fact about it is stored once, in its own fold. A reference to another thing is a link, never a copy of that thing's
  data. That is about third normal form. A fact with many values (the flowers a run evaluated) is a set of links, not
  a list copied into a field: fourth normal form's point. The owner navigates them as an object database: from an
  item to the items it is linked to, by name.
- **Stocks, flows and rollups are the aggregates over time.** They count entities in states and the moves between
  them, the way an OLAP cube aggregates facts (the events) along dimensions (the materializations and their fields).
- **Views join at read time.** A page's question ("what is this incident about?", story 8) joins entities through their
  links when it is asked. Its answer is denormalized and disposable; nothing is written back.

**The fold is a streaming, incremental map-reduce.** Each event is mapped to the items it is about and reduced into
each one's fold as it arrives, and the links and counts kept beside them are updated the same way. Nothing in this
proposal reads the whole record, at the start or later (the long-run cost rule: what a step costs must not grow with
the record).

## 2. The test for a separate materialization

**A thing gets its own materialization when it has its own identity and its own lifecycle.** Identity: a key that names
it and nothing else (an incident's `INC-42`). Lifecycle: states it moves through on its own, by events about it
(an incident is opened, mitigated, resolved), not only by what happens to something else.

- Identity without a lifecycle is a fact with an id: it stays an event, or at most a small materialization that is never
  chained (a chat message is written once and does not move).
- A lifecycle without its own identity is a state of something else: a field of that thing's materialization (a team's
  `quiet`, `busy`, `incident`).
- **Never copy one entity's data into another's fold.** A team in an incident carries `incident: T-881` (a reference
  to the thread), not the thread's first message, nor the incident's title or severity. The copy goes stale when the
  incident is retitled or its severity changes, and the same fact is then stored twice and can disagree. The page
  reads the title through the link when it is drawn.

## 3. Two worked examples

### A team, an incident and a chat thread

Story 8's model: a chat collector's messages, threads, the incident tool's webhooks, and each team's state.

| Thing | Identity | Lifecycle | So |
|---|---|---|---|
| message | its id | none: written once | an event (or a materialization never chained) |
| thread | `T-881` | open, quiet, closed | a materialization |
| incident | `INC-42` | opened, mitigated, resolved | a materialization |
| team | `payments` | quiet, busy, incident | a materialization |

The links between them, and where each comes from:

```
 message ──thread──▶ thread          N:1   a field holding another's key (message.thread)
 thread ──incident──▶ incident       N:1   a field (thread.incident), declared
 team ──incident──▶ thread           N:1   a field set with the state (story 8: the reason carried)
 incident ── team                    N:M   events naming both (incident.opened names a team and an incident)
 message ──caused──▶ team.state            causation (classify-team's run, causedby the message)
```

The team's materialization holds only the team's facts and the key of the thread that put it in an incident. "What is the
incident about?" is a view: team → thread → incident, joined when the page asks (story 8's `cause of`).

### The Iris experiment: flowers and runs

An experiment classifies iris flowers. Each flower is measured once; each run trains a classifier and evaluates it on
many flowers; each flower is evaluated by many runs.

```
 flower.measured   {flower: f-017, species: setosa, sepal_length: 5.1, ...}
 run.started       {run: r-04, model: knn, k: 5}
 run.predicted     {run: r-04, flower: f-017, predicted: setosa}       (one per flower the run evaluates)
 run.finished      {run: r-04, accuracy: 0.953}
```

| Thing | Identity | Lifecycle | So |
|---|---|---|---|
| flower | `f-017` | measured (and nothing after) | a materialization, never chained |
| run | `r-04` | started, evaluating, finished | a materialization |
| a prediction | `(r-04, f-017)` | none | a link between a run and a flower, with what was predicted |

- `run.predicted` names two objects (OCEL 2.0's event-to-object relation), so **run evaluates flower** is an N:M
  association: a run evaluates 150 flowers, a flower is evaluated by 12 runs.
- **Not in the run's fold:** a list of its 150 flowers. **Not in the flower's fold:** a list of the runs that
  evaluated it. Each is a set of links (4NF), counted and followed, never a field that grows without bound.
- The run's `accuracy` is its own fact (its `run.finished` says it). A flower's "share of runs that classed it right"
  is an aggregate over the links, a rollup, read when asked; never folded into the flower.

## 4. Associations, first class

An association is a kind of link between two materializations. It says:

| | | Example |
|---|---|---|
| **two materialization types** | the ends | run, flower |
| **a role** | what the link means, read from one end | evaluates (its inverse: evaluated by) |
| **cardinality** | 1:1, 1:N or N:M, and at each end whether a link is optional | a run evaluates `1..*` flowers; a flower is evaluated by `0..*` runs |
| **its source** | how a link is known | an **event naming several objects** (`run.predicted`); a **field holding another's key** (`thread.incident`, object-to-object); **causation** (`causedby`) |
| **declared or inferred** | invariant 11 | declared in `relations:`, or inferred and drafted by modelling2 |
| **its links** | how many, now | 1,800 |

**Held as links in the item index.** Today the index's `links` table (`rid, rel, dst`, read through the `item_links`
view) holds a relation field's values only. It would also hold a link for each pair of items one event folds into
(the event's kind as the source), and for each `causedby` that crosses from one item to another. Each is written as
the fold takes the event, never found later by a scan. Beside them, per association, a few counts kept as links are
added and removed: links in all, items at each end with at least one, the most one item has. Cardinality is read
from those counts, at no cost.

**Declared** as a relation is today, with two optional keys:

```yaml
materializations:
  run:
    relations:
      flowers: {materialization: flower, inverse: runs, role: evaluates, cardinality: N:M}
```

A relation has no way to say "from events naming both" today: the link comes from a field. The proposal adds
`from: run.predicted` (the kind of event whose naming both makes the link) for an association with no field.

**Inferred** by modelling2, from what its step 4 (`projinfer/joins.py`) already finds:

- **containment**: a field of one kind whose values are contained in another kind's key values is a reference
  (`thread.incident`); a part of its own key contained in another's is a parent (a step under its CI run: 1:N);
- **overlap**: one event about objects of two kinds (step 4's overlap case: an order, a courier and a vehicle) is an
  event-to-object association between them;
- **cardinality counted from the links**, never assumed from the test that found them: the most links one item has
  at each end, and the share of items with none.

Each is drafted as a change (stamped `# inferred`, through the judge and the Inbox as modelling2's others are), and
shown dashed until it is written.

## 5. Stocks and flows only where something is controlled

**A materialization does not automatically get a chain.** More materializations means more entities and more links, not more
dynamics. A stock and its flows are drawn where a goal holds something about those items; elsewhere a materialization is
an entity on story 9's diagram, and nothing is missing.

**What drafts chains per materialization today:**

- Coherence's note `materialization-not-chained` (`coherence.py`) is raised for every materialization whose items move and
  whose states fewer than two stocks count.
- The note is taken as a request (`numbers/requests.py`, `TAKEN_NOTES`), and the rule tier answers it with
  `numbers/chaindraft.py`: a stock per waiting state, a flow per move, their equations, for every such materialization.
- `chain-without-goal` then suggests goals on the chain it drafted: the goal follows the chain.
- `numbers/systemdraft.py` sizes a system by its stocks, counting 3 or 4 for a materialization not yet chained
  (`stocks_of`), as if every materialization will become a chain.

**What would change:**

- The note is raised only for a materialization a goal reads (declared, or one the owner asked for), or one the owner asks
  to see in Dynamics. Otherwise none: a materialization with no chain is a sound entity.
- The order turns round: a goal first, then the chain it needs (the stocks it holds and the flows that move them), so
  `chain-without-goal` drafts nothing on its own.
- `systemdraft` sizes a system by its stocks as they are, and by its materializations and their associations, not by
  chains it expects.
- Chains already written stay (nothing is taken away from the owner's model).

## 6. The item page: one "Related" section, grouped by association

Today an item's relatives are spread over four places: *What it touched* (`neighbours | as graph`), *Each neighbour*
(`neighbours | as table`), *Related* folded under *More about it* (the preset `item-relations`), and the related
items' lanes in *Its timeline* (`with relations`). One section replaces the first three, a group per association,
each item said by its describing field (story 8's `said`) and its state. Items that share a link with this one (the
other flowers a run evaluated: its peers through the association) are counted in the group's heading, not listed.

A run's page:

```
 RELATED
 evaluates · flower · 150 (N:M, from run.predicted)                                              ▾
   f-017  setosa, sepal 5.1                measured     predicted setosa
   f-052  versicolor, sepal 6.4            measured     predicted virginica
   ... 148 more · all 150 →
 part of · experiment · 1 (N:1, field run.experiment)
   iris-baseline  "k-NN against the tree"  running
```

A team's page:

```
 RELATED
 incident · thread · 1 (N:1, field team.incident)
   T-881  "checkout API returning 500s for about a third of requests"   open
 named with · incident · 1 (N:M, from incident.opened)                        inferred
   INC-42  "Checkout API elevated 5xx"   opened
```

C1 Table with `group` (built) over `all | item $item | items | associations | as table`: columns `association`
(the group: role, materialization, count, cardinality, source), `item` (`link to item`), `said`, `state`, and the link's
own words when it has them (`predicted`). *How it compares* and *Its fields among its peers'* (the item against
others of its own kind: not an association) stay as they are. *What caused it*, upstream and downstream, is story 8's
panel and `causes` / `caused`; causation as an association shows here only when the model declares it or modelling2
has inferred it.

## 7. Build order, in small steps

Each is a commit with its tests; each reads the item index, never the record.

1. **Story 9's table, from what exists:** `associations` from declared relations alone, cardinality counted from
   `links` (counts per end, read once per relation in one indexed query), `as table`. The page's table.
2. **C6's options** for the diagram (story 9): cardinality end marks, an edge's words from a template, dashed for
   inferred, nodes grouped by system. Then `as graph`.
3. **The association counts kept as links fold**, so cardinality is a read, not a count, on a large index.
4. **Event-to-object links:** an event folded into items of two materializations writes a link between them (its kind
   the source); `relations:` takes `from:`. Measured on a record of a million events: the fold's cost per event.
5. **The item page's Related section** (`items | associations`), replacing *What it touched*, *Each neighbour* and
   *Related*, after the owner approves its mockup.
6. **modelling2 drafts associations**: step 4's references and parents, and overlap's event-to-object pairs, as
   relations with their role and counted cardinality, stamped inferred.
7. **Chains only under goals** (section 5): the note narrowed, `chain-without-goal` reversed, `systemdraft` sized
   as it is.
8. **Causation as an association** (`causedby` crossing items, counted as it folds), last: the costliest to keep
   and the least often asked.

## 8. Questions for the owner

1. **A link's own facts.** A prediction has a value of its own (`predicted: virginica`). Keep it on the link (the
   index's link gains a few fields), or make `prediction` a materialization keyed `(run, flower)` with no lifecycle?
   Recommended: on the link, while it has no lifecycle; a materialization once it moves (reviewed, disputed).
2. **Chains already drafted.** Leave chains modelling drafted for materializations no goal reads, or let the improver
   propose retiring them? Recommended: leave them; retire only when the owner asks.
3. **A materialization with no lifecycle** (a message, a flower measured once): keep it as a materialization (it has a page and
   links), or say on its page that it reads as an event? Recommended: keep it, and story 9's diagram says "no
   states" in its box.
