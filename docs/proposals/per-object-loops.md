# Proposal: per-object loops and reactions in the model

Status: proposed (2026-12-06), for the owner's decision. Context: the insight hunt's build order, step 3 (per-object
loop shapes and a reaction form). `ergostat/numbers/dyninfer/shapes.py` finds three shapes on the object graph, and
`ergostat/numbers/shapedraft.py` drafts each into the model as far as the model language can say it today. This
proposal is the rest: four forms the language lacks, each a change to its concepts that only the owner makes. Nothing
here is built.

## What is drafted today, with the language as it is

| shape found | what it says | drafted as | what is lost |
|---|---|---|---|
| **convergence** | "live Pods per ReplicaSet reach its spec.replicas after 100% of 39 changes (another parent's: 8%), median 7 s" | the children's materialization (live until a record says they ended, each naming its parent) and the parents' (their field); a stock of the live children; a stock of the children **missing**, summed over the parents by SQL over the two materializations' views, and one of the children **beyond** the field; two `external` blocks on one agent, one making children (`out:` the children made) held at 0 missing, one removing them held at 0 beyond | each parent's own setpoint: the goal holds a sum, so one parent short and another over cancel nowhere but are not told apart on the goal (section 2) |
| **scaler law** | "desiredReplicas = ceil(currentReplicas before x previous utilization / target) (or a clamp) on 96% of 23 up-moves (the best copy: 9%)" | the deciding objects' materialization (decision, reading, target, count); the reading averaged over the objects as the sensed stock (SQL); the decisions summed as a stock, their rises the valve; a goal at the target's median; the law in the block's words | the law itself (no equation reads an object's own fields), and each object's own target (section 3) |
| **reaction** | "Started follows OOMKilled on the same object after 100% of 5 (shifted at random: 0%), median 8 s" | a materialization of the objects the trigger happens to, `waiting` on the trigger and `answered` on the reaction; a stock of those waiting, the flow answering them, a goal holding the waiting at 0, an `external` block acting through the flow, `driven-by` the stock | nothing, when the reaction lands on the trigger's own object; when it lands on an object that references it (a NotReady node's pods), section 4 |

A reaction is drafted only when it is strong (5 triggers or more, followed on 80% of them, at most 5% as often with
its triggers shifted at random, on at most a tenth of the objects of its kind); a weaker one is a candidate, for an
Inbox question ("does X answer Y?"), never written.

## 1. A sensor on one object's quantity

The HorizontalPodAutoscaler senses *each* service's CPU utilisation, a number its own record carries. A stock counts
items or sums a field over them; the `events:` sensor (owner, 2026-12-06) reads the newest event of a type, whichever
object it is about (and a watch's type holds every kind). None reads one object's number. Today the reading is
averaged over the objects by SQL over the deciding objects' materialization, which is right only while every object has the
same target.

Proposed: `per: KEY` on an `events:` or a materialization sensor, the newest value **per object** (`events: {source:
k8s-feed, type: k8s.watch}, where: {object.kind: HorizontalPodAutoscaler}, value: object.status.utilization, per:
object.metadata.uid`), its value each object's latest. The goal on it is held by each object (`per: item`, as today's
per-group goal, SPEC section 8), and a block serving it is told which objects break it.

## 2. A goal per group whose setpoint is the group's own field

"Each ReplicaSet's live pods at its spec.replicas": today's `per: FIELD` holds every group to one setpoint (a literal,
or the one value an outer block sets). Here each group has its own.

Proposed: `hold: "== parent.desired"` on a goal with `per: parent`, the setpoint read from the object the group is
named for (the relation `parent` names, its field `desired`). Its value is the worst group's error, and its `loop.off`
names the groups off, as today. The convergence draft would then be one goal and one block, not two summed stocks: the
surplus and the shortfall are one error, its sign the valve (make or remove).

Until then the two summed stocks are drafted, as above. One parent short and another over do not cancel (each is a
`MAX(..., 0)`), but the goal cannot say which parent is off.

## 3. A law over an object's own fields

The scaler's law is `ceil(X_prev x M / T)`, clamped, on each object's own fields. An equation reads stocks, flows,
auxiliaries and parameters, never an object's field, and a block's `identify:` fits a law of its input stock.

Proposed: an `identify:` with `law:` naming the object fields it reads, `law: "ceil(prev(count) * prev(reading) /
target)"`, judged on the object's moves (up-moves exact, against every single field copied and against the reading
shuffled across moves: the checks `shapes.scaler_laws` makes). It is the decision replay the insight hunt asked for
("law exact k/n on moves; beats copy of X by ...") as part of the model, not only of its words.

## 4. A reaction across a reference, and a cascade per object

- **Two loops on one controller** are in the language now (owner, 2026-12-06): the convergence's making and removing
  loops are drafted as two `external` blocks on one agent, as modelling3 drafts a controller's second loop.
- **A reaction across a reference.** A NotReady node's pods are evicted: the trigger is on the node, the reaction on
  its pods. (On aws-sim the node controller also writes NotReady on each pod, so the reaction is found and drafted on
  the pod; a record that says it only on the node is not drafted.) A materialization is keyed by one id, so the waiting
  objects (pods on a NotReady node) need a materialization keyed by the pod that also reads the node's state through the
  relation. Proposed: a materialization's kind may set a state on every item whose relation names the event's object
  (`on: {relation: node}`), as a join folds today but on the related items' side.
- **A cascade per object.** The HPA's decision is the Deployment's spec.replicas, which is the ReplicaSet's setpoint:
  HPA -> ReplicaSet is a cascade. The cascade's outer loop is in the language now (`out: goal.INNER`, judged on what
  it hands on), but it hands one setpoint to the inner goal; with section 2 the inner goal's setpoint is each parent's
  field, and the outer block would write that field of the parent it decided for. Proposed: `out: goal.INNER` on a
  per-group goal sets the field of the group it decided for. Not drafted today: the scaler and the convergence are
  written as two loops, the link said in neither.

## The decisions asked of the owner

1. Section 1: a per-object sensor (`per: KEY` on an `events:` or a materialization sensor). Yes / no / later.
2. Section 2: a per-group goal held at the group's own field. Yes / no / later.
3. Section 3: a law over an object's own fields on `identify:`. Yes / no / later.
4. Section 4: a materialization kind setting the state of the items related to the event's object; a cascade per object.
5. Whether a weak reaction is an Inbox question, or only a line on the controller's page.
