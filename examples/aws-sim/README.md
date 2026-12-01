# AWS event simulators, and a simulated company

Four simulated AWS event streams, shaped like what EventBridge delivers, for an ergostat model to record and its
modelling to draft projections, chains and goals from: EC2 instances, EBS volumes (attached to the EC2 fleet's
instances), ECS tasks and RDS DB instances. Beside them, one simulated company at three speeds (*The world*, below):
its servers (Kubernetes, a load balancer, the load; many events), its deploys and pages (minutes to hours) and its
customers' support tickets (hours to days), each a stream of its own and all one world. This folder is not a system
of its own (it has no `ergostat.yaml`): copy the programs beside a model and add the blocks of `ergostat.example.yaml`
to it.

**You run the collectors; modelling drafts the model.** `ergostat.example.yaml` declares nothing but the streams (a
daemon and a program block naming it, for each) and `uses: modelling` with `ai: true`: no systems, stocks, flows,
auxiliaries or roles. ergostat records the streams' events, and modelling drafts the model from them: projections for
the events no projection takes, then the stocks, flows, chains and goals that count those projections' objects. Its
drafter runs as soon as events wait unexplained, then at most every 10 minutes (`draft-every`) while some still do,
within `ai-daily`; the first projections usually appear within minutes of the first tick (the feeds print their
backfill at once), and the stocks, flows and goals over the drafter's and the improver's next runs (the improver at
most every 3 minutes, `every`). With AI off nothing is drafted: the events are recorded and wait.

**What it spends.** The example turns all of modelling's AI on: `ai: true`, `accept: all` (every change the judge
and the reviewer pass is written at once, recorded as by policy; only actions on the world wait for you), `pages:
auto` (questions answered with a page when you ask, and the page designer unasked: a page for each projection, Inbox
entry kind and goal that has none, each new Inbox entry and stuck goal investigated before you open it, a page for a
question asked again; at most `pages-daily`, 10 drafts a day, each saved by policy under `accept: all`, and only
while more than a fifth of `ai-daily` is left) and `ai-daily: 50`, the one daily cap for all of it: at most 50
dollars a day, and it spends only while there is work (events no projection takes, requests, changes to review, pages
with none), never because money is left. To turn it down: a lower `ai-daily` (10 is the template's default), `accept:
auto` (removals, rewires, renames, redesigns and goals wait for you) or `owner` (every change waits), `pages: ask`
(pages only when you ask) or `off`, a lower `pages-daily`, or `ai: false` (nothing drafted, nothing spent). `reference.yaml` is
the answer a good modeller would draft from these streams (systems infra, delivery and support; each service's ready
pods as the HPA's stock; its offered load, p95 and 5xx share; the helpdesk's unsolved tickets and a person answering
them): kept to compare modelling's drafts with, and never loaded.

| File | What |
|---|---|
| `ec2_stream.py` | EC2 instances: RunInstances, CreateTags, Reboot/Stop/Start/Terminate, ModifyInstanceAttribute; state-change notifications |
| `ebs_stream.py` | EBS volumes: CreateVolume, CreateTags, Attach/Detach/DeleteVolume; EBS volume notifications. Attaches to the EC2 fleet's running instances (`--ec2`) |
| `ecs_stream.py` | ECS Fargate tasks: RunTask, StopTask; task state changes PROVISIONING to STOPPED |
| `rds_stream.py` | RDS DB instances: Create/Modify/Reboot/Stop/Start/DeleteDBInstance; RDS DB instance events |
| `helpdesk_stream.py` | The slow stream: customers (organizations on a plan, with seats, and their people) and their support tickets, in their own words, from a helpdesk's webhooks; reads the world's minutes (`--world`) |
| `world.py` | The world: one company's load, servers, deploys, alerts and incidents, minute by minute; its own stream (the load) and `world.jsonl` |
| `k8s_stream.py` | The world's Kubernetes cluster, as a watch delivers it |
| `lb_stream.py` | The world's load balancer: target health, metrics, a sampled access log |
| `deploy_stream.py` | The world's CI runs and rollouts |
| `paging_stream.py` | The world's alerts, pages and incidents |
| `sim_common.py` | What they share: the clock, ids, AWS's envelopes, delivery, the modes |
| `check_streams.py` | Checks a stream: identities, times, each lifecycle state's completions |
| `ergostat.example.yaml` | Every stream as a collector (a daemon and a program block naming it), and `uses: modelling` with `ai: true`: nothing else |
| `reference.yaml` | The model a good modeller would draft from the streams, to compare modelling's drafts with; never loaded |

Standard library only, Python 3.10 or later. The shapes are written from memory of AWS's: close, but not checked
against AWS.

## Running them

Each line printed is `{"event": "aws.eventbridge", "data": EVENT}`, AWS's event whole in `data`.

```sh
# batch: a whole stream as files (3 days from 2026-11-20 08:00 UTC, at AWS's own pace)
python3 ec2_stream.py batch --events ec2.jsonl --expected ec2.json --state ec2-state.json
python3 ebs_stream.py batch --ec2 ec2-state.json --events ebs.jsonl --expected ebs.json
python3 ecs_stream.py batch --events ecs.jsonl --expected ecs.json
python3 rds_stream.py batch --events rds.jsonl --expected rds.json

# tick: one step of a fleet kept in --state: what was delivered since the last tick (for a program block's run:)
python3 ec2_stream.py tick --state .ec2-sim.json

# live: tick every --every seconds, forever, to standard output
python3 ec2_stream.py live --every 10
python3 ebs_stream.py live --every 10 --ec2 .ec2-sim.json

# serve: an ergostat daemon (docs/SPEC.md section 9.7): a tick for each run it is handed
python3 ec2_stream.py serve --state .ec2-sim.json
```

In ergostat, each is a **collector**: a daemon running `live`, and a program block that names it with no schedule
(`ergostat.example.yaml`). ergostat starts the daemon once and records every `{"event": ...}` line it prints, as it
prints it (docs/SPEC.md section 9.7: an event line tagged with no run is the collector's own).

```yaml
daemons:
  ec2-feed:
    run: python3 ec2_stream.py live --state .ec2-sim.json --speed 60 --every 10 --backfill 6h --seed 1
  ebs-feed:
    run: python3 ebs_stream.py live --state .ebs-sim.json --speed 60 --every 10 --backfill 6h --seed 2 --ec2 .ec2-sim.json
blocks:
  ec2-feed: {type: program, daemon: ec2-feed, description: EC2 instance events (simulated)}
  ebs-feed: {type: program, daemon: ebs-feed, description: EBS volume events (simulated)}
```

`serve` answers runs it is handed instead (a block with `every:`), and `tick` starts a process for each tick: both
work, but a collector is the simpler shape for a stream.

Options: `--seed` (the same seed gives the same fleet), `--size` (the live count it keeps near; `--instances` is the
same), `--expected FILE` (each resource's true state, rewritten every tick; batch writes `expected.json`), and:

| Option | Modes | Default | What |
|---|---|---|---|
| `--speed N` | all | 60 (batch: 1) | Lifecycles run N times faster than in AWS. Events are never stamped in the future |
| `--backfill D` | tick, live, serve | `6h` | On a first start (no state file), D of history, printed at once on the first tick |
| `--catch-up D` | tick, live, serve | `12h` | After a stop longer than D, only the last D of the gap is simulated |
| `--state FILE` | tick, live, serve | `.NAME-sim.json` | Where the fleet is kept between ticks and restarts |
| `--every S` | live | 10 | Seconds between ticks |
| `--start`, `--days`, `--events` | batch | 2026-11-20T08:00:00Z, 3, `events.jsonl` | When the stream starts, how long it lasts, where it goes |
| `--ec2 FILE` | ebs | none | The EC2 fleet's state file, to attach volumes to its instances |

## The world: one company's servers, deploys and pages

The world's streams describe one company running one product, a shop (`web`, `api`, `checkout` and `search` on
Kubernetes behind a load balancer), so that causes cross streams and a dashboard can follow them: load rises, pods
saturate, latency and 5xx rise at the load balancer, an alert pages someone, an incident opens, customers write in
(`helpdesk_stream.py`), their tickets are linked to the incident, the fix deploys, the tickets are answered.

| File | Speed | What it prints |
|---|---|---|
| `world.py` | fast | The world itself (below), and its own stream: the load offered to each service each minute (`load.minute`: requests a second and its parts, diurnal, weekly, growth, burst; an input no valve controls), and `world.jsonl` for the slow streams |
| `k8s_stream.py` | fast | `k8s.watch`: Pods, ReplicaSets, Deployments, HPAs and Nodes as a watch delivers them (ADDED, MODIFIED, DELETED), and Events (Scheduled, FailedScheduling, Pulled, Started, Killing, OOMKilled, BackOff, Evicted, NodeNotReady, SuccessfulRescale, ScalingReplicaSet, ...) |
| `lb_stream.py` | fast | `lb.target` (a target's health: initial, healthy, unhealthy, draining, unused), `lb.metrics` (a target group's minute: requests, 2xx/4xx/5xx, the load balancer's own 5xx, p50/p95/p99, healthy hosts) and `lb.access` (a sample of the access log, delivered every five minutes) |
| `deploy_stream.py` | medium | `ci.run` (a run queued, building, testing, deploying, then success, failed or rolled_back) and `cd.rollout` (Progressing, Complete or Aborted) |
| `paging_stream.py` | medium | `alerts.webhook` (firing, resolved), `paging.webhook` (a page triggered, acknowledged, escalated, resolved; about 1% delivered twice) and `incident.update` (opened, acknowledged, identified, linked, mitigated, resolved, a postmortem drafted and published) |

Each file's docstring has every field. The shapes are vendor-neutral where a vendor would be named (a paging
service, an alert manager, a CI server); Kubernetes's and the load balancer's are written from memory, close but not
checked.

**The world is a small queueing model, not noise.** The load follows a diurnal curve (lowest at 03:00 UTC, highest at
15:00), a weekly shape (weekends at 65%), a slow growth (3% a week), short bursts and noise. A service's capacity is
its ready pods, each a few workers, as an M/M/c queue: latency's percentiles and the overload's shed requests follow
utilisation (Erlang C). The HPA is a real controller on CPU (target 60%, five minutes' stabilisation on the way down),
so there is a real loop for ergostat to find; the deployment controller rolls out 25% at a time; the scheduler packs
pods onto nodes, and a cluster autoscaler adds a node when a pod cannot be scheduled and drains one under half used.
Deploys come a few a day per service in working hours (weekdays 13:00 to 22:00 UTC); about 6% fail their tests.
Monitoring pages whoever is on call this week; an urgent page becomes an incident, whose responder rolls back a bad
version, raises an HPA's ceiling, or waits out a dependency or a node.

**Scenarios** (`--scenario NAME[:TARGET][@WHEN]`, repeatable; WHEN a duration after the world was made, `-2h` for
its history; without `@`, 10 minutes after; in batch, after `--start`, default 2 h):

| Scenario | What happens, across the streams |
|---|---|
| `bad-deploy` (default `api`) | A version that fails a quarter of its requests ships through the pipeline; 5xx rise as it rolls out; HighErrorRate fires, pages, an incident opens and the responder rolls back (web and checkout: the canary check rolls back by itself first) |
| `memory-leak` (default `search`) | A version whose pods grow with what they serve until OOMKilled (faster at the day's peak), restarting and backing off; PodRestarting pages, not urgently; a fix ships 6 to 16 hours later |
| `node-failure` | The busiest node goes NotReady; its pods go unready, are evicted after 5 minutes, and are scheduled elsewhere; the node is replaced |
| `traffic-spike` (default `web,api`) | The offered load rises about threefold for 30 to 60 minutes: the HPA climbs to its ceiling, pods wait for new nodes, latency and shed requests rise until they are Ready |
| `dependency-outage` | The orders database is slow for 20 to 75 minutes: api and checkout slow down (their CPU falls, so the HPA does not help), HighLatency pages, the incident waits it out |
| `random` (the default) | Faults at random under `--seed`, about one every 12 simulated hours, and short bursts of load |
| `none` | No random faults: only the named ones |

**One world for every stream.** Each stream runs its own copy of the world, deterministic under `--seed`: a simulated
minute draws from a generator seeded by the seed and that minute alone, so how the ticks are cut never changes what
happens. The world is defined once, in `--world-def` (default `.world.json`: the seed, the scenarios, when it started
and its speed), by whichever stream starts first; the others read it (and say so, if their own options differ). A new
world starts a day before it was made, so the HPA, the nodes and the deploys have settled; each stream prints only its
own `--backfill` of it (default an hour; deploy and paging a day). To start a new world, stop the streams and remove
`.world.json` and the `.*-sim.json` state files. `world.py` writes `world.jsonl` (`--world`, default `.world.jsonl`):
a line per service per simulated minute, `{"t", "time", "sim", "service", "rps", "p95_ms", "error_rate",
"incident", "deploy"}`, `t` the minute's start as every stream stamps it; `WorldReader` in `world.py` follows it as it
grows. The world's streams run at `--speed 1` by default (the world's minutes are real minutes); `--speed 60` runs a
simulated hour a minute, every stream at the one speed the world was made with.

```sh
# the whole world at once, live, in one folder (each to its own file; ergostat runs them as daemons instead)
for s in world k8s_stream lb_stream deploy_stream paging_stream; do
  python3 $s.py live --seed 6 --scenario random --scenario bad-deploy@30m > $s.out &
done
python3 helpdesk_stream.py live --world .world.jsonl > helpdesk.out &

# a batch: a day of each, from 2026-11-20 08:00 UTC, a bad deploy two hours in
for s in world k8s_stream lb_stream deploy_stream paging_stream; do
  python3 $s.py batch --days 1 --scenario bad-deploy --events $s.jsonl
done                                                     # world.py also writes world.jsonl
python3 check_streams.py world.jsonl k8s_stream.jsonl lb_stream.jsonl deploy_stream.jsonl paging_stream.jsonl
```

Options of the world's streams: `--seed`, `--scenario`, `--speed` (default 1), and in tick, live and serve
`--backfill`, `--catch-up` (after a longer stop only this much of the gap is printed; the world still simulates all
of it), `--state` (default `.NAME-sim.json`), `--world-def`, `--every`; in batch `--start`, `--days` (default 1) and
`--events`. `lb_stream.py --sample` is the share of requests whose access log line is printed (default 0.005).
Each service's numbers are events, with their own times: `lb.metrics` a minute per target group (requests, 5xx,
p50/p95/p99, healthy hosts), a Deployment's `status.readyReplicas` each time its ready pods change, the HPA's
current CPU and replicas each minute; modelling drafts sensors and stocks from them. `k8s_stream.py --sensors` and
`lb_stream.py --sensors` also print push readings (`SERVICE-pods`, `SERVICE-rps`, `SERVICE-p95`, `SERVICE-errors`;
live and serve only, the last five minutes' only) for a model that declares those parts, as `reference.yaml` does;
`ergostat.example.yaml` does not turn them on (a push reading names a part, and there is none to name until one is
drafted or declared).

**The volume, measured** (seed 6, a week in batch at `--speed 1`, which is what `live` prints minute by minute):

| Stream | Lines a minute, mean | Busiest hour | Quietest hour | Bytes a line | A day |
|---|---|---|---|---|---|
| world (load) | 4.0 | 4.0 | 4.0 | 190 | 1 MB |
| k8s | 5.6 | 25.4 | 4.0 | 870 | 7 MB |
| lb | 88 | 176 | 29 | 870 | 111 MB |
| deploy | 0.2 | 0.6 | 0 | 400 | 0.2 MB |
| paging | 0.1 | 0.3 | 0 | 640 | 0.1 MB |

About 98 lines a minute together (1.6 a second), up to 200 at the day's peak; the access log is nine tenths of it
(`--sample 0.001` makes it a fifth). Over that week: 773 pods, 130 nodes (the autoscaler adds and drains a few a
day), 49 CI runs (3 failed their tests, 2 rolled back), 21 alerts and pages and 4 incidents. A batch of a week takes
about 12 s for the access log, 2 s for the rest, and a fresh tick (a day of world) 0.2 s; a stream's state file
is 16 kB (lb: 170 kB, its access log's five minutes held).

## The helpdesk: customers and their tickets

`helpdesk_stream.py` is the world's slow stream (hours to days): a company's customers and the tickets they write to
its helpdesk, each line `{"event": "helpdesk.webhook", "data": EVENT}`, EVENT a vendor-neutral helpdesk's webhook:
`organization.created` / `.updated` (plan, seats, churn), `user.created`, and for tickets `ticket.created`,
`ticket.updated` (with `changes: {field: [from, to]}`), `ticket.comment_added`, `ticket.sla_breached` and
`ticket.satisfaction_rated`, each carrying the ticket as it is after the change (status, priority, assignee, group,
tags, the incident it is linked to, its SLA due times). The file's docstring has every field.

- **Customers**: `--size` organizations at the start (default 120), on free, team, business or enterprise plans with
  1 to 5,000 seats; a few sign up, change plan or seats, or leave each simulated day.
- **Tickets in their own words**: subjects and bodies put together from templates of many parts (an observation, when,
  what they tried, the impact, the ask, a greeting and sign-off in one of five voices: polite, terse, frustrated,
  technical, rambling). Never AI. The ordinary ones (how-to, billing, account access, bugs, feature requests, and "is
  it slow for anyone else?" when nothing is wrong) come from the customers' plans and seats, in business hours (UTC),
  fewer at weekends: the disturbances no valve controls.
- **What the world did**: each minute of `world.jsonl` where a service's error rate or p95 is up brings tickets about
  that service, a few simulated minutes later, naming what they saw: *"Checkout keeps throwing a 502 around 14:02"*,
  *"spinner forever on the search results"*.
- **The team**: six people on shifts (and three engineers) pick up new tickets, slower the more are waiting; they
  answer, ask for details, escalate to engineering, link a ticket to the world's incident (its id, as world.jsonl
  names it) and tell the customer when it is resolved. Customers reply, chase, confirm and sometimes reopen; about a
  third rate the ticket. Each ticket has an SLA policy (premium for business and enterprise): its first reply and
  next reply due, and a `ticket.sla_breached` when one is missed.
- Lifecycle: new → open → (pending → open)* → solved → closed (four days after solved), a solved ticket reopened now
  and then.

Options besides the common ones: `--world FILE` (default `.world.jsonl` beside `--state`; a world line's `t` is the
real time the world stamped it, epoch seconds or ISO, so the two line up on a dashboard whatever their speeds; missing,
a quiet baseline), `--scenario price-change|launch[@WHEN]` (its own disturbances: billing questions after a price
change, how-to questions and requests after a launch; without it, one now and then at random under the seed),
`--sensor STOCK.SENSOR` (after each tick, the unsolved tickets as a push sensor's reading, for a model that
declares that stock: `unsolved-tickets` in `reference.yaml`; the example does not turn it on, and the queue is in the
ticket events). Its defaults are faster than the AWS feeds': `--speed 48` (two
simulated days an hour) and `--backfill 3.5h` (a simulated week). `--speed 1 --backfill 7d` gives a real week.

Measured (seed 7, defaults): a fresh start prints one simulated week at once, 1,872 lines in 0.24 s (139
organizations, about 340 people, 191 tickets, 378 comments, 29 SLA breaches); then about 540 lines a real hour (about 55
tickets). Its state file is about 200 kB: tickets closed an hour ago (real) are forgotten. With a bad deploy in the
world (checkout's errors at 25% for 40 minutes, its incident opened 6 minutes in), 34 customers wrote in about checkout
within the hour; every one was linked to the incident, and once it was resolved they were told: 32 solved, 2 waiting for the customer to confirm.

The support system in `reference.yaml` (the reference answer, not loaded) has the stock it pushes, a flow out of it, and a person's role,
`answer-tickets`, asked every 4 hours, with `moving: {to: answer-tickets-ai, phase: assist}`: when the owner opens
the Inbox entry, the AI candidate drafts its own answer, shown after the owner's and compared
(docs/bible/proposals/ladder-moves.md). It never acts.

### Dashboard purposes to try

The four purposes the world was made for, each a different reader of the same company:

- **An SRE's live service health**: each service's requests a second, p95 and 5xx share (`lb.metrics`), its ready pods against the HPA's replicas, the alerts firing, the nodes not Ready,
  the last hour's OOMKills and FailedScheduling; at real speed, minute by minute.
- **A delivery lead's deploy health**: runs a day by outcome (success, failed tests, rolled back), lead time from
  queued to Complete, rollouts in progress, and the change failure rate: rollouts followed by an incident or a
  rollback within the hour.
- **A support lead's queue and SLA**: unsolved tickets by status and by group, the oldest waiting, first-reply
  breaches today by plan, satisfaction this week.
- **Why are customers writing in today**, across all three: tickets created by category and by service, beside the
  world's error rate and the incidents (a ticket's `incident`), so an outage's tickets stand apart from the ordinary
  ones; and behind each incident, its pages and alerts, the rollout before it and the rollback that ended it.

## Time

The simulation has its own clock, and every event is stamped with the real time that clock maps to. The state file
keeps an anchor: simulated time S0 is real time R0, and real = R0 + (sim − S0) / speed. A tick runs the simulation
only up to the simulated time that maps to now, so:

- **no event is stamped later than when it is printed.** A delivery delay is also in real seconds, and an event is
  printed only once its stamp plus its delay has passed;
- **`--speed` compresses lifecycles**: at 60, an instance that runs ten hours in AWS runs ten minutes. A
  resource's next step always comes at least one real second after its last, because EventBridge stamps whole
  seconds and a 20-second transition at speed 60 would otherwise lose its order;
- **a restart catches up**: the anchor is in the state file, so after a stop the next tick simulates the gap and
  prints its events stamped when they happened (up to `--catch-up` of it). A new `--speed` re-anchors at the
  clock's present: nothing is restamped;
- **`--backfill D`** sets R0 to now − D on a first start. The first tick then prints D of history at once, in about
  the order it happened (EventBridge's delays still apply), so modelling has whole lifecycles to work from at once.

The EBS feed never runs ahead of the EC2 fleet: each tick goes no further than the time the EC2 state file has
reached. It attaches a volume only to an instance that was running at that moment, in the same account and region,
and detaches it when that instance is terminated. Until the EC2 state file exists, it waits and prints nothing.

## The defaults, measured

The defaults (`--speed 60`, `--backfill 6h`, the sizes below) are chosen so that a fresh start gives every state
of every lifecycle at least about 10 completions within the backfill, while keeping each feed's first tick under
8,000 lines. A shorter backfill falls short on the rare branches: at `2h`, EBS's failed creates came to 2 and RDS's
stops to 13. A fresh start of all four with the defaults (seed 7), measured with `check_streams.py`:

| Feed | Size | First tick | Objects | Completions per state (fewest) |
|---|---|---|---|---|
| EC2 | 20 | 3,982 lines, 2.8 MB, 0.1 s | 232 instances | pending 617, running 571, stopping 386, stopped 385, shutting-down 202, terminated 202 |
| EBS | 20 | 3,537 lines, 2.9 MB | 176 volumes | available 868, attaching 724, in-use 709, detaching 590, creating 176, deleting 143, deleted 143, failed 11 |
| ECS | 20 | 7,995 lines, 10.7 MB, 0.2 s | 875 tasks | each of the eight states 827 to 875 |
| RDS | 12 | 1,275 lines, 1.3 MB | 133 DBs | available 382, creating 133, deleted 118, modifying 116, rebooting 101, stopping 47, stopped 47, starting 47 |

After the first tick, each feed prints about a sixth of its backfill per hour (about 2,700 lines an hour for the
four). EBS's failed creates vary with the seed: 10 to 18 for seeds 1 to 5. Through ergostat (the four `serve`
daemons of `ergostat.example.yaml`, without `uses:`), the first runs recorded 17,508 events in under a minute,
none dropped. A restart after a minute's stop left no gap in the events' times. A state file is 60 to 650 kB:
finished resources are forgotten a day after they end, and their ids stay in its used set.

## What is realistic, and what is not here

Kept, because real streams do it:

- **at-least-once delivery**: about 2% of events are delivered twice, with the same `id`, up to 10 minutes apart;
- **out-of-order delivery**: a service's own event arrives 0 to 10 s after its time, a CloudTrail record 5 to 120 s
  after, and about 1% of either 2 to 15 minutes after;
- **failures**: about 5% of instances never get past pending (1% on a restart) and go to terminated; about 8% of
  volume creates fail; about 5% of tasks fail in PENDING (CannotPullContainerError) and go to STOPPED;
- EC2's CreateTags tags volumes as well as instances; instances are tagged in RunInstances, later, or never;
- RDS's own events carry the DB's identifier only, never its `dbiResourceId`, and its status is not a field (the
  EventID and Message say what happened); the instance an EBS notification concerns is only in `resources`.

Not here, on purpose: nothing is planted to trip up a drafter.

- **Every identity is unique.** EC2 instance ids, reservation ids, volume ids and task ids are drawn at random and
  checked against a used set in the state file, so none recurs in any account, across restarts too. An RDS
  identifier is `APP-ENV-N`, N counting up, never used twice in any account or region. Each DB also has a
  `dbiResourceId` (`db-` and 26 base32 characters) in every CloudTrail `responseElements`, the DBInstance
  structure that AWS returns.
- **No field is missing at random.** Every CloudTrail record has `userIdentity.arn`, every RDS event its
  `SourceArn`, every ECS task event its `group`.

`check_streams.py` checks the first: for every object it finds no second owner (an EC2 id in two accounts, an RDS
identifier with two `dbiResourceId`s or one created twice, a `dbiResourceId` on two identifiers) and no second
creation. It also checks that no event is stamped later than it was printed, and counts each state's completions:

```sh
python3 ec2_stream.py live --every 2 | python3 check_streams.py stamp > ec2.tsv     # each line with when it came
python3 check_streams.py ec2.tsv ebs.jsonl ...                                     # exits 1 on a fault
```

## Changes from the earlier simulators

These replace the blind-test simulators, which set traps on purpose. The following were removed:

- the EC2 instance id reused in a second account;
- the RDS identifier reused after a deletion, and the random `app-db-1..999` names that could collide;
- the 3% of CloudTrail records without `userIdentity.arn`, the 3% of RDS events without `SourceArn`, and the 3% of
  ECS task events without `group`;
- the simulated clock stamped onto events. That clock ran at `--speed` times real time, so after 8 hours at 60 the
  events were stamped about 20 days in the future.

The following were added:

- the anchor to real time, `--backfill` and `--catch-up`;
- `serve` for ergostat's daemon protocol;
- RDS stop and start, and AWS's own RDS EventIDs for each change;
- `dbiResourceId`;
- CloudTrail's other fields (`eventID`, `requestID`, `userIdentity`'s account and user);
- EBS tags, and detachment when an instance is terminated;
- ECS `stopCode`, `stoppingAt` and exit codes.

EC2 now uses `sim_common.py` like the other three.
