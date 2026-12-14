# Inferring materializations from a raw event record, without AI

A research spike, 2026-12-01. Nothing in ergostat was changed. The scripts are in
[research/materialization-inference/](../../research/materialization-inference/), standard library only.

## In short

A program can do the owner's manual workflow (find an id, search it everywhere, scope it, drop it from the fields, look
for few-valued fields that are unique in combination with it, write fold rules, check them) over the whole record at
once. It takes about 11 seconds for 123,000 events in plain Python, and the time grows linearly with the record.

- **aws-sim** (123,472 events, 10 streams, 4 simulated days, AI off): 15 kinds of object in the answer key. The program
  put the events of all 15 into one inferred materialization each (13 of 15 with recall 1.00, the CI runs 0.99 and the
  alerts 0.93). It found the
  right key for 13 of 15. Its state signal separates the true states for 9 of 15, and it named the true finished
  state for 8 of the 11 kinds that have one. Running without `item` gives the same result, because a collector's events
  carry no `item`. The hard case is the default for this data.
- **ergostat's own record** (30,209 events from the factory project, a dev record): 16 materializations in the key. With
  `item`, the key was right for 15 of 16, but most materializations came out split into several pieces (event recall of 0.9
  or more for 8 of 16). Without `item`, the key was right for only 6 of 16. ergostat's own events keep their object's
  identity only in `item`, almost never in their data, so without it there is mostly nothing to find. That finding is
  about ergostat as much as about the method.
- **Materializations the key lacks.** On aws-sim the program also drafted 8 materializations that match no true one. Most are real
  objects that the key simply does not hold: a service (its HPA, its load and its scaling events), a deployment
  revision (Deployment and ReplicaSet), the access log's requests as one-event records, and metric series (the
  database's 8 metrics, the 4 target groups, the helpdesk's views). Two are wrong: a ReplicaSet's events landed apart
  from the ReplicaSet, and Deployments were keyed by their image.

## The data

**aws-sim.** I found no recording with all of its sources. The chirp records in `~/.ergostat` and the scratchpad hold
only the four AWS feeds, at most about 10k events. So I ran every simulator in its batch mode:
[`make_aws_data.py`](../../research/materialization-inference/make_aws_data.py), seed 6, 4 days from 2026-11-20. Batch mode
prints the same `{"event", "data"}` lines that the live collectors print, and the script records them the way ergostat
records a collector's line: `source` is the daemon's name, `type` is the line's event, `data` is the data, and `item`
is null. Batch mode is a pure simulation with no ergostat in it, so it needed no container run. Four days of the access
log and the per-minute metrics come to about 600k lines, so those streams are thinned by a fixed stride: one minute in
4 (or 8) for every series alike, and one line in 20 of the access log. The thinning looks only at the source and the
line's event type, never at anything the inference uses. Result: 123,472 events from 10 sources (world, k8s, lb,
deploy, paging, rds, ecs, ec2, ebs, helpdesk).

A large share of the aws-sim events have the type `aws.eventbridge`. The real event type there (RunInstances, an
instance's state change, ECS Task State Change) sits inside `data`, so even the event types had to be discovered.

**The dev record.** `~/.ergostat/ergostat-factory-0d11abaf/events/head.jsonl`: the factory project's own record from
2026-11-25, 30,209 events (agent runs, sensor failures, model changes, modelling requests, gaps, sessions, upgrades and
so on). I did not touch the owner's model called the-job.

**The answer keys.**
- aws-sim: there is no `examples/aws-sim/ergostat.yaml` on main, and none in any worktree or branch.
  `ergostat.example.yaml` declares only the ticket router's materialization, and `reference.yaml` has no materializations. The
  fairest key is the simulators' own checker, `check_streams.py`, whose `observe()` returns, for each event, the
  object's kind, its id and its state. Its `END` holds each kind's final states. I added the helpdesk's organizations
  and people, which the checker treats as identities, as one-event kinds.
- dev: ergostat's compiled model of the repository (`truth_dev.py`, which reads `spec.items`, the built-in materializations
  and the factory's own), applied through each event's `item` (`KIND/ID`) or through the `on:` types.
  `ergostat.run` is left out, because a run's id is on its events only as the started event's id.

I designed the method before reading either key. I read them only to score. After scoring I made one change, a bug
fix: two classes keyed by `item` and by the id inside `item` never met (stage 3). The scores below are after that fix,
and it changed none of the aws-sim numbers and none of the dev summary counts.

## The method

Each event is flattened into `path: value` fields (`flat.py`). `type`, `source`, `item`, the event's own `id` and its
`causedby` are fields like any other. Two derived names are added. A string with `/` or `:` in it (an ARN, a URL, a
provider id) also gives `PATH~last`, its last segment, when that looks like an id, which is how an id is found inside
another value (`aws:///us-east-1a/i-0abc` gives `i-0abc`). A list also gives `PATH[0]`, its first element (the
`resources` of an EventBridge event name the volume first, then its instance).

Then five stages run over the mush (`infer.py`).

1. **Event classes.** Group the events by (source, type). Inside each group, find the few-valued word-like field that
   best explains which fields an event has (the information gain over the events' shapes): `detail-type`, then
   `eventName`; `kind`, then `reason`; a webhook's `type`. Split on it, and repeat at most three levels deep. This
   discovers the event types that `aws.eventbridge` hides. It sometimes splits on a field that later turns out to be a
   state or an attribute (a ticket's `status` or `category`, a CI run's `author`). Stages 3 and 4 put those pieces
   back together.

2. **Each class's subject: what its events are about.** The candidates are fields present in 90% of the class whose
   values are id-shaped: short tokens, integers or ids, never floats, times or prose. Then the tests:
   - *Recurs.* At least half of the field's values are seen in other events, in any field. This is the owner's step 2:
     a value index over the whole record. Bare numbers are matched only under the same entity name (`ticket.id` with
     `ticket_id`), because numbers collide by chance (a byte count is not a resource version). An id seen once is the
     event's own id, unless it is unique per row, outside the source's envelope, and the class has no recurring id
     with a lifecycle (a user created once).
   - *Determines something* (the functional-dependency test, TANE's g3 measure over groups of two rows or more). Some
     few-valued field of the class (an app, an image, a node) is constant within each of the candidate's groups. A
     measurement that recurs by chance (a memory reading, a byte count) leaves every such field mixed. Or, failing
     that, the field's values recur at a steady interval: a series' name, such as a volume's metrics each minute.
   - *Not a reference to another event.* A field whose values are other events' ids (`causedby`) is a link between
     events, not an object.
   - Among the survivors, choose the highest cardinality. On a tie, choose the value found in more events, then the
     path its larger sibling classes chose (a vote, so that small pieces of a split class agree with their family).
   - *Composite keys.* A second field refines the key when it splits each object's events into several objects (a
     version within a service, a name reused in two namespaces). It does not refine the key when most rows carry a
     value that most objects pass through, because that is a state. The fields constant per object with very few
     values (account, region, namespace) are reported as the composite key's prefix: `[account, region, instance-id]`
     is equivalent to `instance-id` alone.
   - Classes split by a field that turns out to name the objects (a series per service, split by `job`) are put back
     together and keyed by that field.

3. **Materializations: join the classes.** Two classes join when their subjects' values overlap. The overlap can be mutual
   (30% each way) or one-sided (80% of the smaller one's values). The key's own derived names (`item` and
   `item~last`) count as one. Siblings (same source and type, same key path, near-identical shape) join even when they
   share no values: one materialization per alert, whatever the alert's name. A class whose values fall into two
   materializations (a Kubernetes Event about a pod or about a node) is a mention class. Each of its rows goes to the
   materialization that owns the row's value, so materializations overlap and one class feeds several.

4. **Folds.** For each materialization, over its items:
   - **Scope fields**: constant per object, at most 10 values (the composite key's prefix).
   - **Attributes**: constant within 95% of objects.
   - **Changing fields**: the latest value wins.
   - **Readings**: classes with many steady-interval events per object. These are a series beside the object, not
     its lifecycle.
   - **The state signal**: the event-class sequence, or a changing word-like field (`d.state`, `lastStatus`,
     `status`). The program takes whichever has the most regular transitions, covers the most events, changes in the
     most objects, and has a start and a finished state.
   - **Start states**: first in at least 90% of their occurrences.
   - **Finished states**: last in 80% of their occurrences, with almost no exits.
   - **Links to other materializations**: a field whose values are another materialization's keys (a pod's node, a node's
     instance through `providerID~last`, a ticket's organization).

5. **Validation.** These rules are proposed as invariants and counted over every object: one start per object,
   nothing after a finished state, only transitions seen at least twice, attributes never changing. Duplicate
   deliveries are counted too (EventBridge's at-least-once: the same `data.id` twice).

**Which parts can be incremental.** Flattening is per event. The class statistics are counters per (source, type) and
per candidate discriminator value. The value index is a counter per value (a sketch at scale). A subject's evidence is
also counters: distinct values (HyperLogLog), recurrence, and FD agreement as counts per (candidate value, probe value).
The join is an inverted index from value to classes with overlap counters. Folds and validations are per-item running
folds, which is what ergostat's materializations already are. Only two decisions are made rather than counted: where a
class splits, and which field is its subject. Both can be re-made cheaply when a counter moves past a threshold, and
cached otherwise.

## Scores

Columns, for each true materialization, against the inferred materialization that holds most of its events:

- **recall / prec**: the share of the true events it holds, and the share of its lifecycle events that are true ones.
  Readings are not counted against it.
- **key c/p**: completeness and purity. Each true object's events in one inferred item, and each inferred item one
  true object. "same" means at least 0.9 both ways.
- **states p/c**: does the inferred state signal tell the true states apart? Each inferred state is mostly one true
  state (purity), and each true state is mostly one inferred state (completeness). The names need not match.
- **finished**: the true final states, and the inferred finished states mapped to true ones.

### aws-sim, 123,472 events (identical with and without `item`)

| true materialization | events | objects | recall | prec | key c/p | states p/c | finished true / inferred |
|---|---:|---:|---:|---:|---|---|---|
| k8s pod | 2180 | 341 | 1.00 | 0.14 | same 1.00/1.00 | 0.69/0.84 | deleted / deleted |
| lb target | 1355 | 341 | 1.00 | 1.00 | same 1.00/1.00 | 1.00/0.98 | unused / unused |
| ecs task | 977 | 108 | 1.00 | 1.00 | same 1.00/1.00 | 1.00/1.00 | STOPPED / STOPPED |
| helpdesk ticket | 771 | 109 | 1.00 | 1.00 | same 1.00/1.00 | 1.00/0.45 | (none) / solved |
| helpdesk person | 312 | 306 | 1.00 | 1.00 | same 1.00/1.00 | 1.00/1.00 | (one event each) |
| ec2 instance | 242 | 48 | 1.00 | 0.84 | same 1.00/1.00 | 1.00/1.00 | terminated / terminated |
| ebs volume | 193 | 48 | 1.00 | 1.00 | same 1.00/1.00 | 1.00/0.75 | deleted / deleted |
| k8s node | 191 | 50 | 1.00 | 0.51 | same 1.00/1.00 | 0.98/0.98 | deleted / (a Removing event, unmapped) |
| helpdesk organization | 132 | 131 | 1.00 | 1.00 | same 1.00/1.00 | 1.00/1.00 | (one event each) |
| ci run | 119 | 21 | 0.99 | 0.75 | same 0.90/1.00 | 0.67/1.00 | success, failed, rolled_back / success, rolled_back |
| rollout | 40 | 20 | 1.00 | 0.25 | same 1.00/1.00 | 1.00/1.00 | Complete, Aborted / merged with ci run |
| page (incident) | 29 | 14 | 1.00 | 1.00 | same 1.00/1.00 | 1.00/1.00 | resolved / resolved |
| alert | 28 | 14 | 0.93 | 1.00 | same 1.00/1.00 | 1.00/1.00 | resolved / resolved |
| rds instance | 8 | 1 | 1.00 | 1.00 | no | 0.50/1.00 | deleted / none |
| cloudwatch alarm | 2 | 1 | 1.00 | 1.00 | no | 0.50/1.00 | (none) |

Of 15: right key for 13, event recall of 0.9 or more for 15, states told apart (0.8 or more both ways) for 9, and the
finished state found for 8 of the 11 that have one.

**Why pod precision is 0.14 and node precision 0.51.** The pod materialization also holds the Kubernetes Events about pods
(Scheduled, Pulled, Started, Killing) and the pods' metrics. The key counts neither as a pod's events, although a
hand-written model would fold the Events into the pod. The metrics should have been marked as readings, and they were
not (*What it gets wrong*). The same goes for the node's Events.

**Inferred materializations that match nothing (8).**
- Real objects that the key lacks:
  - a *service*: its HPA, its load each minute, its app metrics, and its scaling Events, keyed by the service's name.
  - the *access log's requests*: 22,080 one-event records keyed by `trace_id`. These are not worth a materialization. They
    should be shown as records.
  - three *metric series*: the database's 8 metrics, the 4 target groups' metrics, and the helpdesk's view counts.
    All three are readings with no lifecycle.
- Wrong or half-wrong:
  - *Deployments and ReplicaSets keyed by image*: 22 revisions, really a ReplicaSet each. Keying by image is a
    defensible object, but the Deployment itself (4, long-lived) is lost.
  - the *ReplicaSets' SuccessfulCreate and SuccessfulDelete Events* as a materialization apart from their ReplicaSets.
  - the pod materialization counted here, because most of its rows are metrics.

### The dev record, 30,209 events

| true materialization | events | objects | with item: recall / key / states p/c | without item: recall / key / states p/c |
|---|---:|---:|---|---|
| ergostat.agent | 13436 | 28 | 0.92 / no / 1.00/1.00 | 0.83 / no / 1.00/1.00 |
| session | 372 | 5 | 0.42 / same / 1.00/0.39 | 0.63 / no / 1.00/0.52 |
| ergostat.modelling-request | 194 | 58 | 0.29 / same / 1.00/1.00 | 0.12 / no / 1.00/1.00 |
| ergostat.model-change | 157 | 44 | 0.64 / same / 1.00/0.95 | 0.14 / no / 0.00/0.00 |
| ergostat.goal | 111 | 60 | 0.33 / same / 1.00/1.00 | missed |
| pool | 111 | 3 | 1.00 / same / (one state) | missed |
| gap | 67 | 27 | 0.97 / same / 1.00/1.00 | 0.39 / no / 1.00/1.00 |
| knowledge | 34 | 17 | 1.00 / same / 1.00/0.50 | 0.50 / no / 1.00/0.25 |
| ergostat.report | 18 | 18 | 0.61 / same / 1.00/1.00 | 0.61 / same / 1.00/1.00 |
| upgrade | 17 | 3 | 1.00 / same / 1.00/1.00 | 0.35 / same / 1.00/1.00 |
| situation | 14 | 4 | 1.00 / same / 1.00/1.00 | 0.29 / no / 1.00/1.00 |
| ergostat.decision | 11 | 11 | 1.00 / same / 1.00/1.00 | 1.00 / same / 1.00/1.00 |
| ergostat.action | 7 | 5 | 0.29 / same / 1.00/1.00 | 0.29 / no / 1.00/1.00 |
| research | 4 | 1 | 0.25 / same / 1.00/1.00 | 0.25 / same / 1.00/1.00 |
| intervention | 3 | 3 | 0.33 / same / 1.00/1.00 | 0.33 / same / 1.00/1.00 |
| lesson | 1 | 1 | 1.00 / same / 1.00/1.00 | 1.00 / same / 1.00/1.00 |

- With `item`: right key for 15 of 16, recall of 0.9 or more for 8, and states told apart for 13. A finished state was
  found for 1 of the 3 materializations the model gives finished states. ergostat.agent's true finished state, retired,
  never happens in this record.
- Without `item`: right key for 6 of 16, recall of 0.9 or more for 2, states told apart for 11, and 2 materializations
  missed entirely (goal, pool).
- Fields: the inferred attributes and changing fields cover between 0 and 5 of each materialization's shown and folded
  fields. Many of those fields never occur in these events (gap declares 44). The rest are dropped by the thresholds:
  a field must be in a fifth of the items, and in at least two.
- 27 inferred materializations match nothing. They are mostly the controllers' decisions per block, the AI-held notes, the
  model's redesign runs, leases and ergostat's start and stop. These are real event streams that the model has no
  materialization for, not mistakes. The rest are the agent runs keyed by their log file (each `agent.ran` is a run: a real
  object, ergostat.run, which the key cannot score).

## How long it takes

On this Mac, under a load average of about 18 (other sessions running), one pass from scratch:

| events | read and flatten | infer | of which: classes, value index, subjects, join, folds |
|---:|---:|---:|---|
| 10,000 | 0.1 s | 0.8 s | 0.05, 0.16, 0.41, 0.02, 0.15 |
| 30,000 | 0.3 s | 2.7 s | 0.21, 0.49, 1.56, 0.06, 0.34 |
| 60,000 | 0.7 s | 5.4 s | 0.46, 0.99, 3.28, 0.12, 0.57 |
| 123,472 | 1.4 s | 10.7 s | 0.88, 1.99, 6.56, 0.24, 1.04 |

The time is linear: about 90 µs an event, 60% of it in the subject tests, whose FD probes rescan a class once per
(candidate, probe) pair. Kept as counters, that cost is per event and never repeated. The dev record (30k events, many
small classes) takes 1.6 s.

## What it gets wrong, and why

1. **Two objects sharing an id are merged.** A CI run and its rollout have the same `run`, so the program made one
   materialization of both. The key separates them (a rollout is `service#run`). Joining by value cannot tell "the same
   object" from "a different object named after it". Their classes differ in type family and in shape, and that
   should split them into two materializations linked by `run`.
2. **An identifier with no constant attribute in its class is rejected.** The FD test needs some few-valued field
   that is constant per object. `ergostat.modelling-request.held` and `.answered`, `loop.holding` and `loop.off`, and
   `pool.measured` have none, so they stayed unkeyed. This explains most of the dev record's low recall (modelling
   request 0.29, goal 0.33). The test should compare against a random baseline instead of demanding agreement of
   0.98.
3. **One-object streams.** The orders database is one object (`orders-db`). The program rejects a key of one value and
   keyed its 8 events by their event code. The CloudWatch alarm is the same. A stream about a single object needs its
   own rule.
4. **Readings detected by the class's interval only.** The pods' metrics live under a short-lived key and were thinned
   to every 8 minutes. Their intervals per pod looked irregular, so they were kept as lifecycle events. That is where
   the 0.14 pod precision comes from. The per-value cadence that the subject test already uses would have caught them.
5. **Long-lived objects keyed by a changing attribute.** The highest-cardinality rule picked a Deployment's image (22
   values) over its name (4). For an object that lives as long as the record, the name and the image both pass every
   test. A lifetime test (values that stay all the record long are the object, values that come and go are its
   versions) would choose.
6. **ergostat's own events, without `item`.** A model change's `made` event carries no id in its data, and its later
   events refer to it only by `item`. Nothing can recover those objects from data alone, except through `causedby`
   chains, which the program uses only as links. The dev record's no-item scores mostly measure this, not the method.
7. **Numbers under different names.** `ticket.requester_id` never meets `user.id`. Bare numbers are matched only by
   entity name, because their values collide by chance. A containment test against a chance baseline would link them.
8. **Composite keys were barely exercised.** Neither dataset has a true composite key: every object has an id that is
   unique somewhere. The search for refining fields (a second field that splits an object into several) ran, and once
   it chose wrongly (`run + stageStatus` for a few CI events). The full lattice search of the database literature
   (TANE, HyUCC) was not needed here, and remains untested. A synthetic set with keys such as (namespace, name) reused
   across namespaces, or (ticket number per organization), is the next test.

## The next improvements, in order

1. **Follow `causedby`.** An event with no id of its own belongs to the object of the event that caused it, when both
   are in the same type family. This recovers ergostat's runs and model changes without `item`. Separately, ergostat
   could write each object's id into its events' data. That is a finding for ergostat, not for the method.
2. **Replace the FD gate with evidence against chance.** Count how far a candidate's groups agree beyond what random
   groups of the same sizes would. Add a lifetime test (values come and go, or stay). Together these fix items 2 and
   5 above, and they stay counters.
3. **Split a materialization where two type families share an id.** Different shapes and different state signals make two
   materializations, with a link between them (item 1 above).
4. **Mark readings by per-value cadence.** Show them as series beside the object, not as its states.
5. **A synthetic set of composite keys and episodes** (an alert name that fires and resolves again and again: key plus
   episode), to exercise the lattice search and the episode split.
6. **Run it incrementally inside the modelling loop** as counters per event batch. Re-make the two decisions (the
   class split and the subject) only when their evidence moves. Offer the drafts as ergostat materializations (the key,
   `on:` from the state signal, fields from the attributes) for the improver to judge. The improver's AI would then
   check drafts, not search the record.

## The owner's workflow, done by the program for one aws-sim object

This is the output of [`walkthrough.py`](../../research/materialization-inference/walkthrough.py) on the aws-sim record,
lightly trimmed. Each step is one the owner does by hand.

```
STEP 1. Run queries, find something interesting, take an id out of it.
  events per class (the record's shapes; the top 12):
      23279  k8s-feed/k8s.watch[kind=HorizontalPodAutoscaler]
      22080  lb-feed/lb.access
      15933  ebs-feed/aws.metricstream
      ...
  the instances' state changes, by resources[]~last: 48 values, each seen 2 to 5 times; take i-79e7599ed130fd3cd

STEP 2. Search for i-79e7599ed130fd3cd across ALL events, in any field.
     1469 events  ec2-feed/aws.metricstream                        under dimensions.InstanceId
       10 events  ec2-feed/aws.eventbridge[EC2 Instance State-change Notification]
                                                                   under resources[]~last (5), d.instance-id (5)
        2 events  k8s-feed/k8s.watch[kind=Node][type=MODIFIED]     under o.spec.providerID~last
        2 events  ec2-feed/aws.eventbridge[CloudWatch Alarm State Change]
                                                                   under d.configuration.metrics[]...dimensions.InstanceId
        2 events  ec2-feed/aws.eventbridge[CloudTrail][TerminateInstances]
                                                                   under d.requestParameters...instanceId, d.responseElements...instanceId
        1 events  ec2-feed/aws.eventbridge[CloudTrail][RunInstances]
                                                                   under d.responseElements.instancesSet.items[].instanceId
        1 events  ebs-feed/aws.eventbridge[event=attachVolume]     under resources[]~last
        1 events  k8s-feed/k8s.watch[kind=Node][type=ADDED]        under o.spec.providerID~last
        1 events  k8s-feed/k8s.watch[kind=Node][type=DELETED]      under o.spec.providerID~last
        1 events  ebs-feed/aws.eventbridge[event=detachVolume]     under resources[]~last

STEP 3. Scope it down: keep the classes whose events are ABOUT it (it is their subject), drop the ones that
  only mention it (another object's events that name it), and the readings (a series beside it).
    about it:   ...[CloudTrail][RunInstances]           (key d.responseElements.instancesSet.items[].instanceId; lifecycle)
    about it:   ...[EC2 Instance State-change Notification] (key resources[]~last; lifecycle)
    about it:   ec2-feed/aws.metricstream               (key dimensions.InstanceId; a reading class)
    about it:   ...[CloudTrail][TerminateInstances]     (key d.responseElements.instancesSet.items[].instanceId; lifecycle)
    mentions:   ebs-feed/...[event=attachVolume], [event=detachVolume]  (its subject is the volume: a link volume -> instance)
    mentions:   k8s-feed/k8s.watch[kind=Node][...]      (its subject is the node's name: a link node -> instance)
    mentions:   ...[CloudWatch Alarm State Change]      (its subject is d.state.value: wrong, see item 3 above)

STEP 4. Remove the id: it is the key, not a field. Each class names it its own way:
    RunInstances:          d.responseElements.instancesSet.items[].instanceId
    State-change:          resources[]~last  (= d.instance-id, resources[])
    metricstream:          dimensions.InstanceId
    TerminateInstances:    d.responseElements.instancesSet.items[].instanceId  (= d.requestParameters...instanceId)

STEP 5. Which few-valued fields are unique in combination with it: candidate composite keys.
    over the 289 lifecycle events of all 48 such objects, fields in every class:
      account        arity  1   constant in 100% of objects  -> scope, part of an equivalent composite key
      detail-type    arity  2   constant in   0% of objects  -> changes within an object: state-like
      region         arity  1   constant in 100% of objects  -> scope, part of an equivalent composite key
      source         arity  1   constant in 100% of objects  -> scope
    is any few-valued combination unique per object WITHOUT the id? (it would be the key itself)
      (account): 1 groups for 48 objects -> not a key
      (detail-type): 2 groups for 48 objects -> not a key
      (account, detail-type): 2 groups for 48 objects -> not a key
    so the key is the instance id, or equivalently [account, region, source, instance id]

STEP 6. Fold-up rules: the state from the events, the fields set by them.
    state signal: d.state (chosen over the event class, detail-type, d.eventName)
    starts in ['pending'], finished in ['terminated']
    transitions seen (directly follows, how many objects):
      pending -> running                       47
      shutting-down -> terminated              47
      running -> shutting-down                 46
    attributes (set once): instanceId, availabilityZone, privateIpAddress, reservationId, ...
    changing fields (latest wins): detail-type, d.eventName, d.eventTime, d.state, d.userIdentity..., ...
    readings beside it: ['aws.metricstream']
    the object i-79e7599ed130fd3cd folded: states pending -> running -> shutting-down -> terminated
      instanceId: i-79e7599ed130fd3cd
      availabilityZone: us-east-1b
      privateIpAddress: 10.1.16.8
      reservationId: r-79e7599ed130fd3cd
      eventName: TerminateInstances  (last)
      sourceIPAddress: autoscaling.amazonaws.com  (who terminated it)

STEP 7. Validate the fold-ups over every object, and keep the rules that hold as invariants.
    48 objects checked; violations: none
    invariants proposed: one start state per object; nothing after a finished state; only the transitions
    above; attributes never change; a duplicate delivery (the same event id twice) folds once.
    duplicate deliveries among them: 7
```

In ergostat's terms, the draft is a materialization `instance`. Its key is the instance id under any of its four names (or
`[account, region, instance-id]`). It moves pending, then running, then shutting-down, then terminated, by `d.state`.
It is finished at terminated. Its attributes are the zone, the IP and the reservation. It has a CPU and status-check
series beside it, and links from the volume that attaches to it and from the Kubernetes node that runs on it. Every
one of the 48 instances in the record satisfies it.

## The scripts

| file | what it does |
|---|---|
| `make_aws_data.py OUT` | runs every aws-sim simulator in batch mode and writes `OUT/events.jsonl` |
| `flat.py` | reads a JSONL record and flattens each event into fields (with the `~last` and `[0]` derived names) |
| `infer.py` | the five stages; `infer(times, rows)` returns the classes, subjects and materializations |
| `run.py EVENTS [--no-item]` | prints the inferred materializations and the time each stage took |
| `walkthrough.py EVENTS [ID]` | the owner's seven steps for one object, printed |
| `truth_dev.py MODEL OUT` | writes ergostat's materializations, read from a compiled model, as the dev answer key |
| `score.py aws\|dev EVENTS [TRUTH] [--no-item]` | scores against the key (read only there) |

To reproduce: `python3 make_aws_data.py /tmp/aws`, then `python3 score.py aws /tmp/aws/events.jsonl`. For the dev
record: `uv run python truth_dev.py ergostat.yaml truth.json`, then `python3 score.py dev EVENTS truth.json
[--no-item]`, with EVENTS the factory project's `events/head.jsonl` copied out.
