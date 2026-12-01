# AWS event simulators

Four simulated AWS event streams, shaped like what EventBridge delivers, for an ergostat model to record and its
modelling to draft projections, chains and goals from: EC2 instances, EBS volumes (attached to the EC2 fleet's
instances), ECS tasks and RDS DB instances. This folder is not a system of its own (it has no `ergostat.yaml`):
copy the programs beside a model and add the blocks of `ergostat.example.yaml` to it.

| File | What |
|---|---|
| `ec2_stream.py` | EC2 instances: RunInstances, CreateTags, Reboot/Stop/Start/Terminate, ModifyInstanceAttribute; state-change notifications |
| `ebs_stream.py` | EBS volumes: CreateVolume, CreateTags, Attach/Detach/DeleteVolume; EBS volume notifications. Attaches to the EC2 fleet's running instances (`--ec2`) |
| `ecs_stream.py` | ECS Fargate tasks: RunTask, StopTask; task state changes PROVISIONING to STOPPED |
| `rds_stream.py` | RDS DB instances: Create/Modify/Reboot/Stop/Start/DeleteDBInstance; RDS DB instance events |
| `helpdesk_stream.py` | The slow stream: customers (organizations on a plan, with seats, and their people) and their support tickets, in their own words, from a helpdesk's webhooks; reads the world's minutes (`--world`) |
| `sim_common.py` | What they share: the clock, ids, AWS's envelopes, delivery, the modes |
| `check_streams.py` | Checks a stream: identities, times, each lifecycle state's completions |
| `ergostat.example.yaml` | The four as daemon program blocks, in a model with `uses: modelling` and `ai: true` |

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
`--sensor STOCK.SENSOR` (after each tick, the unsolved tickets as a push sensor's reading: the support system's
`unsolved-tickets` stock in `ergostat.example.yaml`). Its defaults are faster than the AWS feeds': `--speed 48` (two
simulated days an hour) and `--backfill 3.5h` (a simulated week). `--speed 1 --backfill 7d` gives a real week.

Measured (seed 7, defaults): a fresh start prints one simulated week at once, 1,872 lines in 0.24 s (139
organizations, about 340 people, 191 tickets, 378 comments, 29 SLA breaches); then about 540 lines a real hour (about 55
tickets). Its state file is about 200 kB: tickets closed an hour ago (real) are forgotten. With a bad deploy in the
world (checkout's errors at 25% for 40 minutes, its incident opened 6 minutes in), 34 customers wrote in about checkout
within the hour; every one was linked to the incident, and once it was resolved they were told: 32 solved, 2 waiting for the customer to confirm.

The support system in `ergostat.example.yaml` has the stock it pushes, a flow out of it, and a person's role,
`answer-tickets`, asked every 4 hours, with `moving: {to: answer-tickets-ai, phase: assist}`: when the owner opens
the Inbox entry, the AI candidate drafts its own answer, shown after the owner's and compared
(docs/bible/proposals/ladder-moves.md). It never acts.

### Dashboard purposes to try

- **A support lead's queue and SLA**: unsolved tickets by status and by group, the oldest waiting, first-reply
  breaches today by plan, satisfaction this week.
- **Why are customers writing in today**: tickets created by category and by service, beside the world's error rate
  and the incidents (a ticket's `incident`), so an outage's tickets stand apart from the ordinary ones.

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
