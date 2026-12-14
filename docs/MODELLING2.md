# modelling2: materializations inferred by programs, no AI

`modelling2` is a second way of modelling a model. Its one job, in this version: read the raw event record and
infer the materializations it holds, with programs only (no AI, no money), in many small, frequent steps, and keep
improving them. It is used **instead of** `modelling`, never beside it (`check` refuses both: `two-modellings`).
The design and its parts: [SPEC §12e2](SPEC.md); the method: [docs/research/materialization-inference.md](research/materialization-inference.md).
Its inference with the settings searched by successive halving: [modelling_halving](MODELLING_HALVING.md).
Another strategy over the same parts, active learning by uncertainty sampling: [MODELLING_ACTIVE.md](MODELLING_ACTIVE.md).
Another way of choosing among the same candidates, by a genetic algorithm: [MODELLING_GENETIC.md](MODELLING_GENETIC.md).
A variant deciding each candidate with a Kalman filter: [MODELLING_KALMAN.md](MODELLING_KALMAN.md).
modelling2 and then the record's stocks, flows, control loops and cascades, drafted into the model: [MODELLING3.md](MODELLING3.md).

## Switching

In your `ergostat.yaml`, change the `use:` line of your modelling entry:

```yaml
uses:
  modelling:
    use: modelling2
    with:
      accept: all                 # write each materialization the judge passes, at once (leave it out: each waits in the Inbox)
```

Remove the `with:` settings only `modelling` takes (`ai`, `ai-daily`, `model`, `pages`, `discover`, `record-use`,
`ladder`, `review`, `redesign`, ...): `check` says which it does not know. `modelling2` takes only these:

| Setting | Default | What it does |
|---|---|---|
| `accept` | owner | `all`: each materialization the judge passes is written at once (by policy); `auto`: the same for what modelling2 drafted; owner: each waits for you in the Inbox |
| `fitness` | 0.95 | the least share of its sampled events a candidate must take with a key (and no violation) |
| `coverage` | 0.05 | the share of events read that may stay unexplained before the candidate finder stops drafting |
| `backfill` | 100000 | the first read starts this many events back from the record's end; never the whole record |
| `ignore-events` | [] | events left unexplained on purpose (`'debug.*'`, `'collector-x debug.*'`) |
| `every` | 10s | how often new events are folded, and the least time between each step's runs |
| `regrow` | 1.25 | hysteresis on every decision: a field profiled, a family's key searched and a rejected candidate drafted again only once its evidence grew by this factor |
| `churn` | 20 | the churn budget: the most cost of structural changes written in a day (below) |
| `churn-costs` | {} | each class's cost in place of the defaults (`{additive: 1, modify: 2, split: 3, merge: 3, rekey: 3, delete: 5}`) |
| `shadow-windows` | 3 | windows a change that modifies, splits, merges, re-keys or deletes a materialization spends in shadow |
| `shadow-additive` | 0 | windows in shadow for an additive change (a new materialization, a repair that only adds) |
| `verify-windows` | 3 | windows of record after a change is written before it is verified (and reverted if it regressed) |

These last five are the change pipeline's, and every `modelling_*` template takes them too.

Then `ergostat check`, and restart (or let the engine reload).

## What you will see, and where

- **Materializations pages** (`/ergostat.candidate`, `/ergostat.key`, `/ergostat.field`, the nav's materializations): each
  candidate materialization with its key, event types, states, fields, its confidence (the log-odds that its objects are
  objects: its evidence against chance, a bounded life, kinds of event in order, conservation, attributes its id
  determines, the same in each window, with its prediction of the sample's later events after fitting on the earlier), the bits an event it saves, fitness, violations and why it was rejected (readings, one-event records,
  a duplicate of a materialization you have or of another candidate, short of fitness, a broken constraint, or the judge's
  why); each key
  tested (keyed, grouped, rejected) with its consistency against chance; each field of the record with its class
  (identifier, value, constant), distinct values, empty rate and the event types it is on.
- **`/ergostat.unexplained`**: the groups of events no materialization takes, as with `modelling`.
- **The modelling system's diagrams** (Dynamics, Blocks): the stocks `fields-waiting`, `keys-due`,
  `candidates-folded`, `candidates-validated`, `candidates-written`, `materializations-drifting`, `unexplained-events`,
  `violations` and the setting `validate-batch`, the shares `unexplained-share` and `materialization-shortfall`, each held
  by a goal; the blocks `profiler`, `key-finder`, `candidate-finder`, `validator`, `candidate-writer`, `drift-checker`
  (each a program), `judge`, and two made by goal types: `candidates-checked-adapt` (an integral) and
  `materializations-hold-drift` (a CUSUM).
- **The Inbox** (with `accept:` left as owner): each passed materialization waits there, as a drafted materialization does.
- **Stocks and flows** (modelling_least_squares and modelling_kalman, stage 2): a written materialization's states as stocks
  and its transitions as flows go to the judge like any change. The judge replays them on the record after they were
  made against persistence (the same stocks held still); with `accept: all` one that predicts the stocks better is
  written, one that does worse fails and is never written (SPEC §12e, *Stocks and flows drafted from a materialization's
  states*).
- **Your `ergostat.yaml`**: each written materialization under `materializations:`, stamped `# inferred: <change>` (inferred,
  not declared), in a system of its own when it needs one. `ergostat log`/the model's history has each change.

**Nothing it writes can break your YAML.** Every change modelling2 (or any `modelling_*` template) makes is first
dry-run on your whole model in memory: compiled, checked as `ergostat check` checks it with no error it did not have
already, and everything that reads a materialization (a stock counting its items, a goal on that stock, a dashboard or page
naming it) still resolving. A change that fails is refused at once, saying why, and never written; it shows on its
change's page as refused, with the reasons ([SPEC §12e](SPEC.md), *The whole-model dry run*). Several small changes
to one materialization waiting together are made one change, judged and written once (its title says "N changes to
materialization NAME, as one"), so a materialization is not rewritten again and again.

A new kind of object appears as a candidate after a few dozen of its events (the next key search: its family new
with 30 events, or grown by a quarter), and as written once the judge passes it.

## The object-centric front end

The key finder (`modelling2 keys`) drafts from the sample in one batch with `numbers/projinfer/objects.py` (the
insight hunt's wave2-2, `modelling2.FRONT = "objects"`; the research templates keep the key search, `front="infer"`).
Nothing is searched: where each identifier value is born and which events name it says what the objects are.

- **Each source's clock.** A family is read on the time its own records carry (the time-like value in 90% of them,
  never in the future, with the steadiest delay), unless that value recurs across records far apart (an object's
  creation time) or its delays mix two times (p90 over 20x p50): arrival order inverts many pairs where sources batch.
- **Identifiers.** Short tokens (never a title or a time) in 80% of a family's records, recurring; every list element;
  integers of id size (1000 or more, seen under another family or path too); and a number counted in each container
  (a repository's pull request numbers) read with its container, a key of two fields, when the container sits at the
  same place in every family it joins and the number recurs across containers. Two paths of a family that pair 1:1 are
  aliases of one object: the composite kept, else the more id-like (long, unshared prefixes: a uid, not a name shared
  by a Deployment and its autoscaler).
- **Kinds.** Each family's own key (its home: in all its records, the most values, the fewest events a value); homes
  whose values are mostly another's are one kind (a third of the fewer's values is enough when the lifecycle outlasts
  the window, unless both families carry a lifecycle of their own: a CI run and its rollout). A home split over two
  kinds or more, not born in it, is a **polymorphic reference** (a k8s Event naming Pods and Nodes): a relation to each,
  never membership.
- **Ownership and lifecycle.** A family belongs to the kind where it has the fewest events an object; elsewhere it is
  a relation. Per kind: discriminators that order its lives, end states (always last; never followed), states merged by
  what follows them, fields typed from their values (a closed list of values only once it has stopped growing, holds no
  ids and does not change within an object), relations (a field holding another kind's keys).
- **What it drafts.** A materialization per kind with a lifecycle, a stateless one per kind without (an entity), and
  rejected drafts saying why: readings (a steady interval, or measurements) and records (no identifier names them).
  Kinds that are only a label their records carry (a host, an image: no lifecycle, three events or more of one family
  an object) hand their families to the key search, which finds keys of several fields.
- **End states** are said on the candidate (`finished`), never declared: declared, check's `wait-unexplained` asks the
  model why items wait in the first state, and the judge fails the draft. How an inferred materialization may declare them
  is the owner's to decide.
- **Self-healing** adds a new kind of event to a written materialization only when the objects of the window make it one
  of the materialization's own (`heal.owned_by`); a family that only names its objects is a relation.

## Its control, in the model

Each decision about *when* to act is a goal or a setting you can see, written with ergostat's feedback primitives
(docs/CONTROL-PATTERNS.md); the programs keep only the computing (the fold, the profile, the key search, the scoring,
the repairs):

| What | Written as | Before |
|---|---|---|
| Healing: when the written materializations have drifted | goal `materializations-hold` on `materialization-shortfall` (the worst one's fall under its level on its newest window), `drift: {threshold: 0.15, least: 1, each: ergostat.heal.scored}`: a CUSUM stepped once a window; `goal.drifted` when it fires | a CUSUM per materialization inside the drift checker |
| Healing: until each drifting one is mended | goal `materializations-mended` (`materializations-drifting` ≤ 0); the drift checker gated by `{any: [materializations-hold, materializations-mended, no-drift]}` | the same program, gated by `no-drift` alone |
| The violations | measured every minute by the health sensor; `no-drift` has `stall: {by: 1, within: 10}` | counted only by the drift checker, which ran only while they were over 0: never |
| How many candidates the validator takes a run | the setting `validate-batch`, stepped by `candidates-checked`'s `adapt:` (up while candidates wait, back to 6 when none does) | 6, fixed in the program |
| Drafting while too much is unexplained, for ever | `events-covered` has `stall: {by: 0.005, within: 30}`: stuck after 30 drafts that leave the share where it was, until it moves | the candidate finder ran every 10 seconds while the share stayed over `coverage` |
| A step run twice on one reading | the gates of the profiler, key finder, validator and writer `fresh: true` (not the candidate finder's: its share is read once a minute, and a fresh gate would hold it that long) | its stock read on the same clock as the step |
| "Decide again only when the evidence grew by a quarter" | the setting `regrow` | 1.25, fixed in the programs |

Kept in the programs, and why: `fitness` and `coverage` are your goals' setpoints, not knobs to tune (no measure says
a different fitness is better: the benchmark scores against an answer key you do not have); the per-materialization
hysteresis (two windows back at its level, three windows between repairs) is state of each written materialization, and a
goal holds one measure, not one per item; the writer has no `stall:` (it also follows the judge's verdicts, so a
closed gate would never open again).

## How a change to your materializations is tried before it is written

Every change to the materializations that moves no stock (a materialization added, rewritten, split, merged or removed; one
modelling2 proposes, or one you or a block propose) is simulated by the judge before anything is written: the newest
events of your record (never all of it) are folded through your materializations as they are and as the change leaves
them, side by side, and the objects compared. The verdict, with its reasons, is on the change in the Inbox:

- **failed** when it would refuse more events or move objects out of a finished state, key fewer of the events it
  reads, leave events no materialization takes, predict the events that came after it was made worse, or leave a goal,
  stock, block, dashboard or page reading nothing, or a state or materialization that is no longer there;
- **passed** when nothing gets worse and it takes or keys more, breaks less, removes a materialization others cover, or
  changes what the objects are (split, merged, other states);
- **inconclusive** when the events show no difference, or too few came after it was made.

It waits until events have come after the change was made (the judge's hold-out, ten minutes by default). A passed
change that removes a materialization, or changes what a goal, stock, block or page would read (the counts are in the
verdict: "stock.x 2 -> 6"), always waits for you, unless `accept: all`.

**A materialization drafted again from the larger record.** A written materialization that drifts and that no repair restores
(two windows) is drafted again from the sample as it is by then, which holds far more than the first minutes it was
drafted on. A draft taking its events is its redraft, never turned away as its duplicate nor for taking no unexplained
event (they are explained: by the one it replaces). It is written beside it as a new version, cited by its drift
(aws-sim's `pod-ip`, drafted at 0.3 minutes from the watch's first listing, keyed a pod and its load balancer target by
one address and read every watch event, keying a fifth of them; from the larger record the pods are drafted as one
materialization keyed by name and the targets as another, with their own lifecycle), and the old one is retired once the
new is verified and nothing reads it. The stocks, flows and goals modelling inferred on the old one are modelling's own and
are drafted again on the new: they make no change of it the owner's; a part you declared, a dashboard or a page does.

**An object's state is its own lifecycle.** A materialization's state is read from its objects' own events (those keyed
by the objects' own id: a pod's watch events by its name), never from another kind of event that names them (the
kubelet's Events about a pod, by their `involvedObject`): those leave the state as it was. A kind of event that ends
its objects' lives (once an object, its last own event in nine objects of ten, never its first: a watch's DELETED) is
their end, a state of its own, whatever its state field still says (a deleted pod's phase still says Running: read as
its state, every pod would stay running for ever, and no stock could count the live ones). Where the watch's events
are one kind, the value of a word field that ends them (`data.type` DELETED) is said in the state:
`state: "'deleted' if data.type == 'DELETED' else data.object.status.phase"`. A state field its own lifecycle ends so
is kept over the candidate's other variants (its kinds of event, no state) when within a bit an object held out of
the fewest: within the noise of the held-out sample, its states say more (aws-sim's pods, 0.6 bits over 65 pods
behind their kinds of event as their states).

**A watch of objects ends them before any has ended.** Where a word field on every one of the objects' own events says
the change (a Kubernetes watch's ADDED, MODIFIED, DELETED; an audit log's created, updated, deleted; a change feed's
insert, update, delete; any case), their word for an end is known before the sample holds one: the one it holds, else
the one a stream saying their making so says (ADDED: DELETED). Their lifecycle is drafted so from the first listing:
the end its own kind of event, first, and an end state; each kind holding their making split in two, their making
(`added`) in the state the kind gives them, the rest a change that leaves the state as it was. aws-sim's pods are
drafted keyed by name with their end from minute 2, where before an end came only with the first DELETED at minute 43.
It is kept over the other variants whenever it holds: no sample before the first end can show what the end is worth.

**What a pod is, not what was said of it, tells its kinds apart.** The search splits a watch's events by what tells
their shapes apart, and on a busy record that is often an attribute of the objects (each app's pods: their service
account) or the watch's own verb (ADDED, MODIFIED). Neither is a state: an app is what a pod is for its whole life, and
an ADDED then MODIFIED pod is one pod alive. In a watch's lifecycle the kinds are told apart by neither (classes that
differ only so are one kind, named by what is left: `pod`, or the phase, `pending`, `running`), the watch's verb is
never its state field, and where its kinds are several states of the objects' lives (a pod pending, then running)
each keeps its own state after the making. Classes of one source and type split by a discriminator, keyed by the same
field, of one shape, the fields of one within the other's, are one kind of object whatever else their groups already
hold (`joins.SIBLINGS_ANY`): the pods not yet running, joined with the scheduler's events naming them, and the running
ones, joined with their metrics. On aws-sim's `loops-act` recording the pods were drafted as a state per app
(`k8s-api`), a pending materialization apart from a running one, or with `ADDED` and `MODIFIED` as their states; they are
now one lifecycle, `pod` or `pending`, `running`, `deleted`, from the first minutes.

## Cleanup: materializations removed, merged or related

Every minute, after healing, the drift checker also tidies the materializations modelling wrote (those stamped
`# inferred:`; the ones you declared are never touched). It looks again each time fifty more events are sampled (at most every five minutes), and
proposes **one change at a time** (six a day at most). Each goes through the judge like any change (dry-run, then
simulated on the events after it) and then the change pipeline below (in shadow, within the churn budget), so you see it in the Inbox with its reason. A removal or a merge waits for you
unless `accept: all`.

- **A materialization that explains nothing is removed.** Each written materialization is held to fixed bars on the sampled
  events: it keys at least 80% of the events it reads, at most 10% break an invariant (refused, out of a finished
  state, an object born twice), and it explains at least half. Under a bar for three looks in a row, modelling2 drafts
  it again (a replacement). If its objects are not objects at all (one object for everything, one event per object,
  or a key with only a few values such as a host), it proposes removing it, saying which.
- **A materialization that is no longer used is retired.** It is removed when its new version (`NAME-v2`, written when an
  upstream change broke it) has held for a while, or when none of its kinds of event have come for seven days. It is
  only removed if nothing reads it (no stock, flow, goal, block, relation, dashboard or page). If something does, the
  reason is logged and the materialization stays. The stocks, flows and goals modelling inferred on a superseded one go
  with it, in the same change, once its new version has stocks of its own (modelling3 drafts them again there) and
  nothing else reads them (no block, nothing you declared): before this, aws-sim's redrafted `pod-ip` stayed for ever
  beside `pod`, read by its own stocks, and the engine folded both. You lose nothing: the record keeps every event. If an idle materialization's
  events come back, the removal is undone.
- **Two materializations of one object are merged.** When two materializations share most of their ids and agree on what
  they say about each one (the same customer, the same total), they are one object's lifecycle written in two. They
  are proposed as one materialization, but only if the merged one breaks no more invariants than the two did apart. The
  merge takes of the dropped materialization only what names the kept one's objects: a kind of event whose objects are
  hardly ever the kept one's (an app's name, where the kept one's are its pods) is left out, and a kind whose
  objects are partly the kept one's is narrowed by the field of its events that tells them apart (a cluster's Events
  name its pods, and its ReplicaSets, nodes and Deployments too: narrowed to `involvedObject.kind == 'Pod'`). Merged
  whole, each ReplicaSet and node would enter the pods' first state and be counted as a pod (aws-sim's `k8s-pod`
  counted 48 of them among its 152 in round 12A).
- **A materialization's events about other kinds of object are narrowed away.** A pods materialization that takes the
  cluster's Events, keyed by the object each involves, holds its ReplicaSets and nodes too, each in its first state
  as a pod. When a kind of event that sets no state names objects its lifecycle never moved, and a field of those
  events says what kind of object each is about (`involvedObject.kind`), the kind is narrowed to the values naming
  its own objects. Only such a field: an object made before the sample reads as none of its own, so no kind is left
  out whole, nor narrowed by another field. (Off for now, `CLEANUP_NARROW`: written and tested in round 13A, not yet
  replayed.)
- **A materialization holding another's objects again is removed.** Two materializations of one lifecycle each (some object
  of each moves): when most of the events one keys are the other's, and its objects are each one object of the
  other's (one for one, and most of the other's), it is the copy: aws-sim's pods keyed by their address (`pod-ip`)
  and its running pods alone (`pod-2`) beside the pods keyed by name. It goes as a superseded one does: only if
  nothing reads it but modelling's own stocks, flows and goals on it, and those go with it once the other has stocks
  of its own.
- **Two objects sharing an id are related, never merged.** For example, a CI run and the rollout named by its
  number share an id but nothing else. The later one gets a relation to the earlier (`role: shares its id with`,
  `cardinality: 1:1`, stamped inferred).

Every cleanup is checked again after it is written. If a merged or related materialization falls under the bars for three
looks, or an idle one's events come back, the change is undone through the judge. A materialization whose cleanup the
judge turned away is left alone for twenty looks, so nothing churns. The log says each cleanup found (`cleanup: ...`),
and the events record each one (`ergostat.cleanup.found`, `ergostat.cleanup.verified`).

## The change pipeline: tried, in shadow, dry-run, rate-limited, verified, reverted

modelling2 (and every `modelling_*` template) may modify, split, merge, re-key and delete materializations, not only add
them; and stage 2 drafts stocks and flows. Each such change goes through one pipeline before and after it is written
([SPEC §12e3](SPEC.md)):

1. **tried**: the judge judges it, as above. A change it fails goes no further.
2. **in shadow**: a change that can lose something (it modifies, splits, merges, re-keys or deletes a materialization) runs
   beside your materializations as they are for `shadow-windows` windows (each the judge's hold-out, ten minutes by
   default): the live events of each window are folded through both, and compared as the judge compares them. One
   window worse (events no longer taken, fewer keyed, objects moved out of a finished state, a dependent reading
   nothing) fails it, and it is never written. An additive change (a new materialization, a repair that only adds) skips
   the shadow unless `shadow-additive` asks for windows.
3. **the dry run**: your whole model compiled and checked with the change, everything that reads a materialization still
   resolving. Refused, never written.
4. **written, within the churn budget**: each class costs (an additive repair 1, a modification 2, a split, merge or
   re-key 3, a delete 5); the costs of what was written in the last day stay at or under `churn`. Over it, a ready
   change waits; the diagram says so.
5. **verified or regressed**: `verify-windows` windows after it was written, your model is replayed beside the same
   model without it on the record since. No worse: verified.
6. **reverted**: a regressed change is undone at once, written as a change of its own (dry-run too), when you set
   `accept: all` and everything it touched was inferred (a materialization stamped `# inferred:`). If it touched a
   materialization you wrote yourself, it is never undone for you: the undoing waits in the **Inbox**.

Where you see it:

- **The modelling system's diagrams**: the stocks `changes-in-shadow`, `changes-ready`, `changes-written` and
  `changes-reverted`, the auxiliary `churn` (the day's cost), the goals `changes-through` (nothing left in shadow)
  and `churn-bounded` (`churn` at or under your budget, read by the judge), and the block `change-pipeline` (a
  program, every minute).
- **`/ergostat.pipeline-change`**: each change's way through: its class and cost, each shadow window's verdict, the
  dry run, why it waits, and its model change; in states shadow, simulated, ready, written, verified, regressed,
  reverted, held (its undoing waiting for you), failed or refused.
- **The model change itself**: failed in shadow (`on: shadow`, the windows), refused by the dry run, or regressed
  with the edit that undoes it.

## The score every strategy climbs

modelling2 chooses each materialization by its own tests. The strategies built on it (`modelling_annealing`,
`modelling_crossentropy`, `modelling_oneplusone`, `modelling_evolution_strategies`, `modelling_adaptive_gain`,
`modelling_gradient`, `modelling_spsa`, `modelling_kiefer_wolfowitz`) search for a better *whole structure* (which
kinds of object, keyed by what, joined how), and each compares structures by one number: projinfer's shared score
(`score.judge`, SPEC §12e2). Fewer bits is better. It has three parts:

- **The code**: every event of the sample coded together in one prequential code (fitted on the earlier half, scored
  on the later): which object it is about, its kind of event given the object's state, its values given the object's
  last. An object's id is coded once, when the object is new, beside the fields that name it; after that, a field is
  left out only when its value is the object's id (a field merely *called* part of the key is coded still). An event
  no kind takes is coded raw. Cutting a lifecycle into two kinds is never cheaper by itself, since both pieces share
  one code.
- **The blunt invariants**: events that cannot be right, whatever they cost to code. A kind of one object (a constant
  key); a kind of one event an object (records); a kind of fewer than five objects each of many events with no
  lifecycle (a key of few values: a host, a channel); events with no key; classes of one kind whose objects never
  meet, or a join naming nothing; objects born twice (a step that comes once an object under modelling2's own key, an
  order created, coming twice: a key that merges objects); two of modelling2's lifecycles merged into one kind (a CI
  run and the rollout named by its number), or one cut over kinds whose objects are one another's; an object moving
  out of a finished state, or an attribute changing in one object.
- **The held-out prediction**: for each kind, how well it codes the events of objects it first sees after the fit.
  A kind that codes its new objects no better than raw predicts nothing held out.

An event that breaks an invariant, or of a kind that predicts nothing held out, is charged as though no kind took it,
and 3 bits more: a structure that breaks one is never cheaper than leaving its events unexplained. Each strategy also
sees the **blunt share** (events unexplained or breaking an invariant); `modelling_oneplusone` keeps a child only when
both its bits and its blunt share are no worse.

What this changed, measured on the synthetic benchmark (`research/materialization-inference/bench/traps.py`: every
synthetic case at both seeds, with names and name-blind, each case's true structure against the same structure with
one known mistake): before, 64 of 184 mistakes scored better than the truth (a key of few values, a constant, records,
a run merged with its rollout, issues merged with pull requests, a ticket keyed by a number that restarts, a lifecycle
cut, a field left uncoded by calling it a key); now none does. modelling2's own choices do not use this score, and its
benchmark results are the same as before, row for row. Three strategies run on the benchmark before and after (seed
101, names, whole record; event F1): annealing on the CI case 0.86 to 0.98 (it no longer merges a run with its
rollout) and on the overlap case 0.85 to 0.83; (1+1) on the overlap case 0.83 to 0.85; cross-entropy unchanged (1.00),
at about twice the time a run (it now codes every event of a structure together, where it cached each kind's code).

## Going back

Change `use: modelling2` back to `use: modelling` (and its settings). The materializations modelling2 wrote stay in your
model as any materialization does; remove one as you would any other. Its state (`<state>/modelling2/infer.db`) is left
where it is and read again if you switch back; delete that folder to start afresh.

The cross-entropy method's variant, [MODELLING_CROSSENTROPY.md](MODELLING_CROSSENTROPY.md): the same steps with the structure chosen by the cross-entropy method (`use: modelling_crossentropy`).
Another search over the same parts: [modelling_annealing](MODELLING_ANNEALING.md) (simulated annealing over the materializations' structure).
Another search over the same parts: [modelling_oneplusone](MODELLING_ONEPLUSONE.md) (a (1+1) evolution strategy, its step size held by the 1/5 success rule).
