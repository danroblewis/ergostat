# A simulated company, as its systems' streams

One simulated company, a shop, and the streams its systems would send, for an ergostat model to record and its
modelling to draft projections, chains and goals from. Every stream is a view of the one world (`world.py`), so a
cause in one shows in the others (*What relates to what*, below): its servers (the load, Kubernetes, a load balancer;
many events), its AWS account (the cluster's nodes as EC2 instances, their EBS volumes, its batch jobs on ECS, its
orders database on RDS), its deploys and pages (minutes to hours) and its customers' support tickets (hours to days).
The AWS streams are shaped as EventBridge and a CloudWatch metric stream deliver them; the others as Kubernetes, a load
balancer, a CI server, an alert manager, a paging service and a helpdesk would. This folder is not a system of its own
(it has no `ergostat.yaml`): copy the programs beside a model and add the blocks of `ergostat.example.yaml` to it.

**You run the collectors; modelling drafts the model.** `ergostat.example.yaml` declares the streams (a daemon and a
program block naming it, for each), `uses: modelling` with `ai: true`, and one role of its own, the ticket router (the
ladder's example, below): no systems, and no stocks, flows, auxiliaries or goals but the router's own. ergostat records the streams' events, and modelling drafts the model from them: projections for
the events no projection takes, then the stocks, flows, chains and goals that count those projections' objects. Its
drafter runs as soon as events wait unexplained, then at most every 10 minutes (`draft-every`) while some still do,
within `ai-daily`; the first projections usually appear within minutes of the first tick (the feeds print their
backfill at once), and the stocks, flows and goals over the drafter's and the improver's next runs (the improver at
most every 3 minutes, `every`). With AI off nothing is drafted: the events are recorded and wait.

**Install ergostat with the discover extra** (`uv tool install 'ergostat[discover]'`, or `uv tool upgrade` an install
that has it): the example turns on modelling's structure discovery (`discover: true`), whose search needs numpy, scipy
and numba. They are an optional extra, installed with ergostat, never at runtime; without it the structure finder
does not run and `ergostat check` says so. Discovery costs no AI and no money: a search of at most 100 s of CPU, at
most once an hour, when the stocks have 60 new readings.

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
them), and the world's true structure (the orders database, the pools, the nodes and jobs; *What relates to what*,
below), the hidden quantity marked: kept to compare modelling's drafts and a structure finder's with, and never
loaded.


| File | Speed | What it prints |
|---|---|---|
| `world.py` | fast | The world itself (below), and its own stream: the load offered to each service each minute (`load.minute`: requests a second and its parts, diurnal, weekly, growth, burst; an input no valve controls), each service's own metrics each minute (`app.metrics`), and `world.jsonl` for the slow streams |
| `k8s_stream.py` | fast | `k8s.watch`: Pods, ReplicaSets, Deployments, HPAs and Nodes as a watch delivers them (ADDED, MODIFIED, DELETED), and Events (Scheduled, FailedScheduling, Pulled, Started, Killing, OOMKilled, BackOff, Evicted, NodeNotReady, SuccessfulRescale, ScalingReplicaSet, ...); `k8s.metrics`: each running pod's CPU and memory each minute, as the metrics API has it |
| `lb_stream.py` | fast | `lb.target` (a target's health: initial, healthy, unhealthy, draining, unused), `lb.metrics` (a target group's minute: requests, 2xx/4xx/5xx, the load balancer's own 5xx, p50/p95/p99, healthy hosts) and `lb.access` (a sample of the access log, delivered every five minutes) |
| `ec2_stream.py` | fast | The cluster's nodes as EC2 instances: RunInstances (by the Auto Scaling service) and TerminateInstances (by the cluster autoscaler, or the group replacing a failed node), state-change notifications, a failed node's status-check alarm; CPUUtilization and StatusCheckFailed_System each minute |
| `ebs_stream.py` | fast | Each node's root volume: created and attached with its instance, detached and deleted with it; VolumeReadOps, VolumeWriteOps and VolumeQueueLength each minute, following the work of the pods on its node |
| `rds_stream.py` | fast | The orders database, `orders-db`: its CloudWatch metrics each minute (CPU, connections, read and write latency, IOPS, disk queue depth, free storage) and its nightly backups' events |
| `ecs_stream.py` | medium | The batch jobs, ECS Fargate tasks a schedule starts: `orders-export` hourly, `reports-nightly` at 02:00 UTC (three shards); RunTask and each task's state changes |
| `deploy_stream.py` | medium | `ci.run` (a run queued, building, testing, deploying, then success, failed or rolled_back) and `cd.rollout` (Progressing, Complete or Aborted) |
| `paging_stream.py` | medium | `alerts.webhook` (firing, resolved), `paging.webhook` (a page triggered, acknowledged, escalated, resolved; about 1% delivered twice) and `incident.update` (opened, acknowledged, identified, linked, mitigated, resolved, a postmortem drafted and published) |
| `helpdesk_stream.py` | slow | Customers (organizations on a plan, with seats, and their people) and their support tickets, in their own words, from a helpdesk's webhooks (`helpdesk.webhook`); the counts of its views every ten minutes (`helpdesk.views`: the work escalated to engineering by status, the unsolved tickets by status); reads the world's minutes (`--world`) |
| `sim_common.py` | | What they share: AWS's shapes (an EventBridge event, a CloudTrail record, a metric stream's record), EventBridge's delivery, and the clock and modes the helpdesk runs on |
| `check_streams.py` | | Checks the streams: identities, times, each lifecycle state's completions, the metric series |
| `ergostat.example.yaml` | | Every stream as a collector (a daemon and a program block naming it), `uses: modelling` with `ai: true`, and the ticket router (the ladder's example) |
| `route_ticket.py` | | The ticket router's free stand-in: what it decides with no AI (`ERGOSTAT_AI="python3 route_ticket.py"`) |
| `reference.yaml` | | The model a good modeller would draft from the streams, and the world's true structure (the hidden quantity too), to compare modelling's drafts with; never loaded |
| `loops.yaml` | | The truth about every control loop the world runs (senses, setpoint, acts on, period, lag, the events that show them), for scoring what inference finds; never loaded |
| `handover/` | | The handover experiment's model: ergostat doing the ReplicaSet's work for Deployments the simulator hands over (below) |

Standard library only, Python 3.10 or later. The shapes are written from memory of the real systems': close, but not
checked against them. Each file's docstring has every field.

## Running them

Each line printed is `{"event": TYPE, "data": ...}`: for an AWS event, `aws.eventbridge` and AWS's event whole in
`data`; for a metric stream's record, `aws.metricstream`.

```sh
# the whole world at once, live, in one folder (each to its own file; ergostat runs them as daemons instead)
for s in world k8s_stream lb_stream deploy_stream paging_stream ec2_stream ebs_stream ecs_stream rds_stream; do
  python3 $s.py live --seed 6 --scenario random --scenario dependency-outage@30m > $s.out &
done
python3 helpdesk_stream.py live --world .world.jsonl > helpdesk.out &

# a batch: a day of each, from 2026-11-20 08:00 UTC, the database slow two hours in
for s in world k8s_stream lb_stream deploy_stream paging_stream ec2_stream ebs_stream ecs_stream rds_stream; do
  python3 $s.py batch --days 1 --scenario dependency-outage --events $s.jsonl
done                                                     # world.py also writes world.jsonl
python3 helpdesk_stream.py batch --days 1 --speed 1 --world world.jsonl --events helpdesk.jsonl
python3 check_streams.py *.jsonl
```

In ergostat, each is a **collector**: a daemon running `live`, and a program block that names it with no schedule
(`ergostat.example.yaml`). ergostat starts the daemon once and records every `{"event": ...}` line it prints, as it
prints it (docs/SPEC.md section 9.7: an event line tagged with no run is the collector's own).

```yaml
daemons:
  rds-feed:
    run: python3 rds_stream.py live --state .rds-sim.json --every 10 --seed 6 --metrics
blocks:
  rds-feed: {type: program, daemon: rds-feed, metrics: true, description: the orders database (simulated)}
```

`serve` answers runs it is handed instead (a block with `every:`), and `tick` starts a process for each tick: both
work, but a collector is the simpler shape for a stream.

Options of the world's streams (all but the helpdesk): `--seed`, `--scenario`, `--speed` (default 1), `--metrics` (its numbers also
as metric samples, *Metrics* below; the helpdesk has it too), and in tick,
live and serve `--backfill` (default an hour; deploy and paging a day), `--catch-up` (after a longer stop only this
much of the gap is printed; the world still simulates all of it), `--state` (default `.NAME-sim.json`),
`--world-def`, `--every`; in batch `--start`, `--days` (default 1) and `--events`. `lb_stream.py --sample` is the
share of requests whose access log line is printed (default 0.005). `k8s_stream.py --sensors` and `lb_stream.py
--sensors` also print push readings (`SERVICE-pods`, `SERVICE-rps`, `SERVICE-p95`, `SERVICE-errors`; live and serve
only, the last five minutes' only) for a model that declares those parts, as `reference.yaml` does;
`ergostat.example.yaml` does not turn them on (a push reading names a part, and there is none to name until one is
drafted or declared).

## The world: one company

The world is one company running one product, a shop (`web`, `api`, `checkout` and `search` on Kubernetes behind a
load balancer; `api` and `checkout` on an orders database), so that causes cross streams and a dashboard can follow
them: load rises, pods saturate, latency and 5xx rise at the load balancer, an alert pages someone, an incident opens,
customers write in (`helpdesk_stream.py`), their tickets are linked to the incident, the fix deploys, the tickets are
answered.

**The world is a small queueing model, not noise.** The load follows a diurnal curve (lowest at 03:00 UTC, highest at
15:00), a weekly shape (weekends at 65%), a slow growth (3% a week), short bursts and noise. A service's capacity is
its ready pods, each a few workers, as an M/M/c queue: latency's percentiles and the overload's shed requests follow
utilisation (Erlang C). The HPA is a real controller on CPU (target 60%, five minutes' stabilisation on the way down),
so there is a real loop for ergostat to find; the deployment controller rolls out 25% at a time; the scheduler packs
pods onto nodes, and a cluster autoscaler adds a node when a pod cannot be scheduled and drains one under half used.
Deploys come a few a day per service in working hours (weekdays 13:00 to 22:00 UTC); about 6% fail their tests.
Monitoring pages whoever is on call this week; an urgent page becomes an incident, whose responder rolls back a bad
version, raises an HPA's ceiling, or waits out a dependency or a node.

**The orders database** (`orders-db`, an RDS `db.r6g.xlarge`) is queried by the api (2.5 queries a request, a quarter
of them writes) and checkout (6, 40% writes), and read by the batch jobs while they run. A query takes its own time,
longer as the database's CPU fills (1 / (1 − u)). Each api pod opens a pool of 8 connections and each checkout pod 6
(held open: so the database's connections are the pods' pools, and the HPA's new pods raise them); a query holds a
connection for its time. When a service's connections are all busy its queries wait for one (a queue that carries
from second to second and minute to minute: a stock), and one that waits 2 s gives up and fails its request with a
5xx. A request's database time (its queries, and their waits) adds to its latency, and a little of it (3%) holds its
worker, so a slow database raises the api's utilisation too.

**The machines.** Each node is an EC2 instance (`m6i.xlarge`) in the node group's Auto Scaling group, and has a root
volume (gp3). A node's CPU is its pods' work; its volume's disk operations are its pods' requests (a few reads and
writes each: search's the most), and its queue length follows them. **The batch jobs** are ECS Fargate tasks a
schedule starts on the `batch` cluster: `orders-export` (one task, hourly at :05, 3 to 8 minutes) and
`reports-nightly` (three shards at 02:00 UTC, 25 to 60 minutes each), each holding two of the database's connections
and adding 60 or 140 queries a second while it runs. ECS is what the company runs beside its cluster: its scheduled
batch work, related to the rest through the one database it loads at night.

**Scenarios** (`--scenario NAME[:TARGET][@WHEN]`, repeatable; WHEN a duration after the world was made, `-2h` for
its history; without `@`, 10 minutes after; in batch, after `--start`, default 2 h):

| Scenario | What happens, across the streams |
|---|---|
| `bad-deploy` (default `api`) | A version that fails a quarter of its requests ships through the pipeline; 5xx rise as it rolls out; HighErrorRate fires, pages, an incident opens and the responder rolls back (web and checkout: the canary check rolls back by itself first) |
| `memory-leak` (default `search`) | A version whose pods grow with what they serve until OOMKilled (faster at the day's peak), restarting and backing off; PodRestarting pages, not urgently; a fix ships 6 to 16 hours later. Each pod's memory creeps up in `k8s.metrics` |
| `node-failure` | The busiest node goes NotReady: its instance fails its system status check (StatusCheckFailed_System 1, its alarm in ALARM after two minutes); its pods go unready, are evicted after 5 minutes and are scheduled elsewhere; the group replaces it (the instance terminated, its volume detached and deleted) |
| `traffic-spike` (default `web,api`) | The offered load rises about threefold for 30 to 60 minutes: the HPA climbs to its ceiling, pods wait for new nodes (instances launched), latency and shed requests rise until they are Ready; the database's CPU and connections rise with them |
| `dependency-outage` | The orders database's storage is degraded for 20 to 75 minutes: every query 40 to 140 ms slower, ramping up over four minutes. Its latency and disk queue depth rise first; the api's and checkout's pools fill, queries wait and give up; their p95 and then 5xx rise at the load balancer (their CPU does not, so the HPA does not help); HighLatency and HighErrorRate page, the incident waits it out, customers write in |
| `random` (the default) | Faults at random under `--seed`, about one every 12 simulated hours, and short bursts of load |
| `none` | No random faults: only the named ones |

**One world for every stream.** Each stream runs its own copy of the world, deterministic under `--seed`: a simulated
minute draws from a generator seeded by the seed and that minute alone, so how the ticks are cut never changes what
happens. The world is defined once, in `--world-def` (default `.world.json`: the seed, the scenarios, when it started
and its speed), by whichever stream starts first; the others read it (and say so, if their own options differ). A new
world starts a day before it was made, so the HPA, the nodes and the deploys have settled; each stream prints only its
own `--backfill` of it. To start a new world, stop the streams and remove `.world.json` and the `.*-sim.json` state
files. `world.py` writes `world.jsonl` (`--world`, default `.world.jsonl`): a line per service per simulated minute,
`{"t", "time", "sim", "service", "rps", "p95_ms", "error_rate", "incident", "deploy"}`, `t` the minute's start as
every stream stamps it; `WorldReader` in `world.py` follows it as it grows. The world's streams run at `--speed 1` by
default (the world's minutes are real minutes); `--speed 60` runs a simulated hour a minute, every stream at the one
speed the world was made with.

## What relates to what

The true structure, as the world computes it (`reference.yaml` writes it as a model). An arrow is a cause; each name
is where a stream prints it.

- **Offered load** (`load.minute`, an input no valve controls) → each service's requests (`lb.metrics`
  RequestCount) → its pods' CPU → the **HPA** (`k8s.watch` HPA status) → its replicas and ready pods (the Deployment's
  `readyReplicas`) → back to its CPU (a balancing loop). Ready pods and the load → its queueing: requests in flight
  and queued for a worker (`app.metrics`), p95 (`lb.metrics`), shed requests (5xx).
- **Pods → nodes → instances**: pods that cannot be scheduled → the cluster autoscaler → a node added = an instance
  launched (`RunInstances`, `EC2 Instance State-change Notification`) and its volume created and attached; a node
  drained = the instance terminated and its volume deleted. Each node's pods' work → the instance's CPUUtilization and
  the volume's VolumeReadOps, VolumeWriteOps and VolumeQueueLength.
- **The api and checkout → the orders database**: their requests (× queries a request) and the running batch tasks →
  its queries a second → its CPUUtilization, ReadIOPS and WriteIOPS → its ReadLatency and WriteLatency. Their ready
  pods (× pool size) and the running tasks (× 2) → its DatabaseConnections. Its writes → FreeStorageSpace falling.
- **The database → the api and checkout** (the outage's direction): its latency × their queries → the connections in
  use (`app.metrics` `db_client_connections_usage{state="used"}`, at most `db_client_connections_max`) → when they
  are all in use, **the queries waiting for a connection (hidden)** → its wait and the queries that give up → the
  services' p95 and 5xx (`lb.metrics`) → HighLatency / HighErrorRate (`alerts.webhook`) → a page → an incident →
  customers' tickets about api and checkout (`helpdesk.webhook`), linked to it.
- **A failed node**: StatusCheckFailed_System and its alarm (EC2) → NodeNotReady (Kubernetes) → its pods evicted and
  rescheduled → its instance terminated by the group → a new instance launched if pods cannot be placed.
- **A leaking version**: a pod's memory (`k8s.metrics`) grows with the requests it serves → OOMKilled at its limit
  (back to its base) → restarts → PodRestarting.
- **Support**: tickets escalated to engineering, by status (`helpdesk.views`), from the tickets support escalates;
  the unsolved tickets by status.

## Metrics

The streams print the world's numbers at a steady interval, each a series with a name and labels as a metrics system
would hold it:

| Stream | Series (name and labels) | Every |
|---|---|---|
| `rds_stream.py` | `AWS/RDS` `CPUUtilization`, `DatabaseConnections`, `ReadLatency`, `WriteLatency`, `ReadIOPS`, `WriteIOPS`, `DiskQueueDepth`, `FreeStorageSpace` {`DBInstanceIdentifier`} | minute |
| `ec2_stream.py` | `AWS/EC2` `CPUUtilization`, `StatusCheckFailed_System` {`InstanceId`} | minute |
| `ebs_stream.py` | `AWS/EBS` `VolumeReadOps`, `VolumeWriteOps`, `VolumeQueueLength` {`VolumeId`} | minute |
| `world.py` (`app.metrics`) | `http_server_active_requests`, `http_server_queued_requests` {`service`, `namespace`, `cluster`}; for api and checkout `db_client_connections_usage` {..., `pool`, `state`: used, idle} and `db_client_connections_max` {..., `pool`} | minute |
| `k8s_stream.py` (`k8s.metrics`) | each running pod's container `cpu` (millicores) and `memory` {`pod`, `namespace`, `app`} | minute |
| `lb_stream.py` (`lb.metrics`) | `RequestCount`, `HTTPCode_Target_2XX_Count` / `4XX` / `5XX`, `HTTPCode_ELB_5XX_Count`, `HealthyHostCount`, `UnHealthyHostCount`, `TargetResponseTime` p50 / p95 / p99 {`targetGroup`} | minute |
| `helpdesk_stream.py` (`helpdesk.views`) | each view's count {`view`}: `Escalated to Engineering: new / open / pending / solved`, `Unsolved tickets: new / open / pending` | ten simulated minutes |

**In ergostat's metrics store, under their own names.** With `--metrics`, each stream also prints its numbers as
metric samples in Prometheus's text exposition format (`name{label="value",...} value timestamp_ms`), delivered with
the event they came from; and each collector in `ergostat.example.yaml` has `metrics: true`, so ergostat writes every
sample to its metrics store under that name and those labels, with `project` and `ergostat_sensor` (the collector's
block name: `rds-feed`, `world-feed`, ...) beside them (docs/SPEC.md section 6, *Metric samples*). Every PromQL panel and
the Query page read them, and its suggestions list them. The names are what the usual exporters would give:

| Collector | Metric names (labels) |
|---|---|
| `rds-feed` | `aws_rds_cpuutilization_average`, `aws_rds_database_connections_average`, `aws_rds_read_latency_average` and `aws_rds_write_latency_average` (seconds), `aws_rds_read_iops_average`, `aws_rds_write_iops_average`, `aws_rds_disk_queue_depth_average`, `aws_rds_free_storage_space_average` {`dbinstance_identifier`}: as cloudwatch_exporter names CloudWatch's |
| `ec2-feed` | `aws_ec2_cpuutilization_average`, `aws_ec2_status_check_failed_system_average` {`instance_id`} |
| `ebs-feed` | `aws_ebs_volume_read_ops_sum`, `aws_ebs_volume_write_ops_sum`, `aws_ebs_volume_queue_length_average` {`volume_id`} |
| `lb-feed` | `aws_applicationelb_request_count_sum`, `aws_applicationelb_httpcode_target_5_xx_count_sum`, `aws_applicationelb_httpcode_elb_5_xx_count_sum`, `aws_applicationelb_healthy_host_count_average`, `aws_applicationelb_target_response_time_p95` (seconds) {`load_balancer`, `target_group`} |
| `world-feed` | `shop_offered_requests_per_second` {`service`}; `http_server_active_requests`, `http_server_queued_requests` {`service`, `namespace`, `cluster`}; `db_client_connections_usage` {..., `pool`, `state`: used, idle}, `db_client_connections_max` {..., `pool`} |
| `k8s-feed` | `container_memory_working_set_bytes`, `container_cpu_usage_seconds_total` (a counter) {`namespace`, `pod`, `container`}, as the kubelet's cAdvisor names them; `kube_deployment_status_replicas_ready` {`deployment`}, `kube_horizontalpodautoscaler_status_desired_replicas` {`horizontalpodautoscaler`}, as kube-state-metrics does |
| `helpdesk-feed` | `helpdesk_view_tickets` {`view`} |

**Measured through ergostat** (`scripts/aws_sim_metrics_measure.py`, in the container: the example with AI off, a
dependency-outage from 40 minutes before the start, 16 minutes of `ergostat run`): 132 live free series under 28 names
(k8s-feed 54, lb-feed 20, world-feed 18, ebs-feed 15, ec2-feed 10, rds-feed 8, helpdesk-feed 7), about 153 samples a
minute. The page's PromQL (`GET /api/query`) read `max(aws_rds_read_latency_average)` (1.3 ms, up to 81 ms in the
outage) beside `sum(http_server_queued_requests{service="api"})` and the api's connections in use (up to 45 of its 48),
by the minute over the last 90 minutes.

The hidden quantity (below) is in none of them. A structure finder selects these series by `ergostat_sensor!=""`
(and a collector's by its name).

## The hidden quantity

One quantity the world keeps drives what is printed and is printed by no stream, on purpose, so that a structure
finder can be scored on whether it finds it: **the queries waiting for a connection in each service's pools**
(`world.db.wait`, per api and checkout; OpenTelemetry would call it `db.client.connections.pending_requests`). It is a
stock: queries arrive at the service's requests × its queries a request; it fills only while every connection is in
use (the pools' size, `db_client_connections_max`, over the database's latency, is what they can serve), and empties
as connections free up and as its queries give up after 2 s. It is zero most of the time, and fills in a
dependency-outage (or a load spike that the pools cannot serve). Its neighbours, all printed: the connections in use
pinned at the pools' size (`db_client_connections_usage{state="used"}` = `db_client_connections_max`), the database's
ReadLatency and WriteLatency (its outflow's rate), the service's requests (its inflow), and the p95 and 5xx at the load
balancer (its wait, and its give-ups). `reference.yaml` names it (`api-pool-waiting`, `checkout-pool-waiting`,
marked `hidden`).

**Score discovery on seed 4, not 6.** Seed 6, the default above, never fills a pool: its dependency-outage adds 71 ms
for 22 minutes, the api's pools peak at 36 of their 48 connections, and the hidden quantity stays 0 throughout (seed 7
neither, at any hour tried). A run scored on seed 6 has nothing to find. Seed 4's outage adds 120 ms for 59 minutes: the
api's pools are full and queries wait for 52 simulated minutes (up to 223 waiting), checkout's for 12 (up to 36); seed 11
fills them too. `scripts/discovery_score.py` runs seed 4 with the outage at 10:00 UTC on a weekday of the world's
calendar, in its busy hours (`plan` prints the true waiting a run would have before it is started), and
docs/research/discovery-scoring.md is its result.

## The volume, measured

Seed 6, a week in batch at `--speed 1`, which is what `live` prints minute by minute (`check_streams.py` counts the
series):

| Stream | Lines a minute, mean | Busiest hour | Quietest hour | Bytes a line | A day | Series | Points a minute |
|---|---|---|---|---|---|---|---|
| world (load, app metrics) | 8.0 | 8.0 | 8.0 | 410 | 4.7 MB | 14 | 14 |
| k8s | 21 | 57 | 14 | 540 | 17 MB | 31 at a time (1,426 pods' over the week) | 31 |
| lb | 88 | 176 | 30 | 870 | 111 MB | 40 | 40 |
| ec2 | 7.8 | 17 | 6.0 | 360 | 4.0 MB | 8 at a time (208 over the week) | 7.7 |
| ebs | 12 | 25 | 9.0 | 350 | 5.9 MB | 12 at a time (312 over the week) | 12 |
| rds | 8.0 | 8.0 | 8.0 | 360 | 4.2 MB | 8 | 8.0 |
| ecs | 0.2 | 0.6 | 0.1 | 1,320 | 0.3 MB | | |
| deploy | 0.04 | 0.6 | 0 | 400 | 0.02 MB | | |
| paging | 0.01 | 0.2 | 0 | 700 | 0.01 MB | | |
| helpdesk (`--speed 1`) | 0.3 | 7.0 | 0.1 | 650 | 0.2 MB | 7 | 0.7 |

About 146 lines a minute together (2.4 a second), up to about 300 at the day's peak; the access log is most of it
(`--sample 0.001` makes it a fifth). **The metrics: about 114 points a minute from about 114 series at any moment**
(about 6,800 an hour, 163,000 a day); over a week 2,015 series in all, as pods, nodes and volumes come and go (a pod's
two series end with it). Over that week: 716 pods, 104 nodes (the autoscaler adds and drains about 15 a day, each an
instance and a volume), 189 batch tasks, 49 CI runs (2 failed their tests, 2 rolled back), 20 alerts and pages, 7
backups. A batch of a week takes about 12 s for the load balancer (its access log), 2 s for each of the rest, and
a fresh tick (a day of world) 0.2 s; a stream's state file is 16 to 31 kB (lb: 170 kB, its access log's five minutes held).

## The ladder's example: the ticket router

`ergostat.example.yaml` has one role of its own, so that modelling's `ladder: draft` has an AI role to draft a cheaper
replacement for: **`route-ticket`**, an AI block (`type: ai`, haiku) started by each new ticket (`helpdesk.webhook`
whose `type` is `ticket.created`). It reads the ticket's subject and category and routes it to one team's queue,
billing, engineering or support. Its decision is an event, `ticket.routed` about `ticket/ID` with `{"queue": TEAM}`,
which the projection `routed-ticket` folds into each ticket's `queue`; it also moves `flow.tickets-routed` into the
running total `routed-tickets`. It is a decision (its outcomes repeat: three queues), so once 20 of its runs are kept
the role drafter tries a rule first (a lookup on the ticket's category, with no AI), else a program the AI tier writes;
what it drafts is offered in the Inbox (answered by policy under `accept: all`), then shadows the router, compared run
by run on what each makes (the agent page's *Its comparisons*), and moves down the ladder from there.

**What it spends.** A haiku call a new ticket, a fraction of a cent; bounded to a dollar a day by its own goal
(`router-budget`, on `ergostat.cost.usd@route-ticket`), whose gate (`router-gate`) stops it once the day's spend is
over. `ai: false` turns off modelling's AI, not the router's: **with AI off, run its free stand-in** in the AI's
place, `ERGOSTAT_AI="python3 route_ticket.py" ergostat run`: it routes by the ticket's category as a first-line
triager would, costs nothing, and gives the role drafter the same kind of runs to draft from.

**Its breaker.** The helpdesk prints its backfill at once (a few hundred tickets), so with the stand-in the router runs
more than 60 times in a minute and its breaker trips. Under `accept: all` it is reset by policy after a cool-down (a
minute, doubled each time, at most 6 times in 24 hours), each reset in the Inbox's answered history; without it, the
Inbox asks you to reset it.

## The handover experiment: a controller of the world's, run by ergostat

The world's code holds real control loops (`loops.yaml`, never loaded, is the truth about each: what it senses, its
setpoint, what it acts on, its period and its lag, and the events that show them): the ReplicaSet replacing pods, the
kubelet restarting a crashed container, the HPA, the cluster autoscaler, the Auto Scaling group replacing a failed
node. The handover turns one of them off in the simulator and runs it from ergostat instead, as a sensor, a goal and a
valve: a few small parts that do what a ReplicaSet does.

**In the simulator** (none of it changes a stream unless asked; the default streams are the same byte for byte):

- `--scenario pod-loss:mailer,resizer,exporter` adds three workers (a Deployment of one pod each, no load, no HPA, no
  deploys) and loses a ready pod of each now and then, on average once every `--loss-every` (default 20m): evicted by
  its kubelet, the node short of memory (an Event `Evicted`, then the pod Terminating and DELETED). The kubelet does
  not restart it; only its ReplicaSet replaces it. The moments are drawn from the seed alone, so every run loses its
  pods at the same moments, whoever replaces them. A target that is a service of the shop (`pod-loss:search`) loses
  that service's pods.
- `--external-controller replicaset:mailer,resizer,exporter` turns the simulator's ReplicaSet controller off for those
  Deployments (they get no deploys either: a rollout needs it). Their Deployments carry the annotation
  `shop.example.com/replicaset-controller: external`; a lost pod stays lost.
- `commands.jsonl` (beside `.world.json`; `--commands`) is the API server: each line a command, read once by every
  stream and applied at its own `at`, so every stream sees it alike. `{"create_pod": {"deployment": D, "key": K},
  "at": EPOCH, "by": WHO}` makes a pod as the ReplicaSet controller would (Pod ADDED, `SuccessfulCreate` whose source
  is WHO, ReplicaSet MODIFIED, then Scheduled, Pulled, Started and Ready); a key already used makes nothing, so a
  repeated command never makes two pods. `delete_pod` and `set_external` (the switch, while the world runs) are the
  others (world.py's docstring).

**In ergostat** (`handover/`: `ergostat.yaml`, 81 lines without comments, and `replace_pods.py`, 12): the loop works on
the aggregate, never on one pod, so the same model serves any number of handed-over Deployments (three here):

- *sensor*: the collector `k8s-feed` (the watch) and the projection `deployment`, one item per Deployment, its state
  computed: `short` while `ready < desired`. The stock `deployments-short` counts the handed-over ones (`where:
  {handed: true}`) that are short, the ones being mended among them.
- *controller*: the goal `deployments-whole`, `deployments-short <= 0`, with `stall:` (no Deployment mended in 15
  minutes of trying: stuck, its gate closed, until the data changes).
- *valve*: `replace-pods`, a program (rung: program, agent `replicaset`), takes each short Deployment (a lease: one run
  an item) while the goal misses, on a fresh reading. For each pod it lacks (`desired - live`) it asks the action
  `create-pod`, keyed `NAME@VERSION#i` by the Deployment's resourceVersion as seen: a run on the same sight asks for the
  same pods, which ergostat's action and the simulator's key each make once. It then gives the Deployment back until
  news of it (or 3 minutes). `create-pod` appends the command, granted with `gate: auto`: the one act on the world.
  Each run also prints `replicaset.synced` (wanted, live, asked): a run whose only work is an action reads to ergostat
  as one that produced nothing, and three of those in a row say the goal is stuck when it is not.

```sh
cp -r examples/aws-sim /somewhere/ && cd /somewhere/aws-sim/handover
ERGOSTAT_HOME=/somewhere/home ergostat run      # (c): an isolated home; no AI anywhere in the model
# to compare, in two other copies of the folder, the same world without ergostat:
sim="--every 5 --seed 6 --scenario pod-loss:mailer,resizer,exporter --loss-every 10m"
python3 k8s_stream.py live $sim > a.jsonl                                                       # (a)
python3 k8s_stream.py live $sim --external-controller replicaset:mailer,resizer,exporter > b.jsonl   # (b)
```

Start the three in the same minute (each makes its own `.world.json`, which keeps its options: the handed-over
Deployments are the world's, not the flag's, once it is made), so their worlds share an origin and lose their pods
at the same moments.

**Measured** (2026-12-03, in the container: the three at once in one world, seed 6 and the same origin, at real
speed, over the 2.3 hours from the first loss, each of the three workers losing a ready pod about every 10 minutes;
ergostat with no AI; scored from the watch events' own times):

| | (a) the simulator's ReplicaSet | (b) switched off, nothing in its place | (c) ergostat's loop |
|---|---|---|---|
| Availability (share of time ready = desired, mean of the three) | 94.5% | 10.5% | 93.0% |
| Pods lost | 38 | 3 (then nothing left to lose) | 34 |
| Recovered | 38 | 0 | 34 |
| Recovery, median | 35 s | never | 54 s |
| Recovery, p95 (max) | 52 s (58 s) | never | 83 s (84 s) |
| Pods made (by) | 38 (replicaset-controller) | 0 | 34 (ergostat-replicaset) |
| Extra pods (overshoot: made beyond lost; most live at once) | 0; 1 | 0; 0 | 0; 1 |
| Duplicate creates (commands; distinct keys) | | | 0 (34; 34) |
| Runs of the valve (leases; actions asked, ran) | | | 34 (34; 34, 34) |

The loop is necessary: with the controller off, each worker's one pod is lost once and the Deployment stays at 0 ready
for the rest of the run (b). Ergostat's loop holds them nearly as well as the simulator's own (c against a), 19 s
slower at the median and 31 s at p95. Its own reaction is about a second (from the event recorded to the command):
the lag is the watch's, a minute's events printed when the minute ends (half a minute on average, up to a minute and a
tick) where the simulator's ReplicaSet acts inside the minute (its pass at 38 to 44 s); the pod then takes 8 to 37 s
to be ready either way. Fewer losses in (b) and (c) than (a): a pod is lost only while it is ready, and the moments are
the same. No duplicate: every run saw a new resourceVersion and asked for one pod; a repeat (the same sight read
again) would carry the same key and make nothing (tests/test_aws_sim_handover.py).

Its diagrams draw the textbook loop: on the Blocks view, r (≤ 0) into the summing junction, the relay
`keep-deployments-whole`, the program `replace-pods`, its flow `deployments-made-whole` summed with the disturbance
`deployments-falling-short` into the stock (1/s), and the projection sensor H back to the junction; on the Dynamics
view one stock between its inflow (the disturbance) and its outflow (the valve's).

**Not here yet.** A handed-over Deployment is never scaled down (the valve makes pods, never deletes them: a surplus,
from a scale-down or a pod back from the dead, stays), and gets no rollouts; a service of the shop handed over keeps its
HPA, which only the simulator's ReplicaSet followed. A Deployment's status is printed when its ready pods change, so a
pod lost before it was ready (pod-loss never does that) would leave the item's `live` stale until the next change.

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

Each simulation has its own clock, and every line is stamped with the real time that clock maps to: real = R0 +
(sim − S0) / speed, the anchor kept in the world's definition (`.world.json`) or, for the helpdesk, its state file. A
tick runs the simulation only up to the simulated time that maps to now, so:

- **no line is stamped later than when it is printed.** A delivery delay is also in real seconds, and a line is
  printed only once its stamp plus its delay has passed (EventBridge's 0 to 10 s, CloudTrail's 5 to 120 s, a
  metric stream's minute or three after its minute, the load balancer's metrics a minute or two after theirs);
- **`--speed` compresses the world**: at 60, a simulated hour is a real minute, every stream at the one speed the
  world was made with;
- **a restart catches up**: after a stop the next tick simulates the gap and prints what happened in it stamped when
  it happened (up to `--catch-up` of it);
- **`--backfill D`**, on a first start, prints D of history at once, in about the order it happened, so modelling has
  whole lifecycles to work from at once.

## What is realistic, and what is not here

Kept, because real streams do it:

- **at-least-once delivery**: about 2% of AWS events are delivered twice, with the same `id`, up to 10 minutes apart;
  about 1% of pages and helpdesk webhooks too;
- **out-of-order delivery**: a service's own event arrives 0 to 10 s after its time, a CloudTrail record 5 to 120 s
  after, and about 1% of either 2 to 15 minutes after; a metric arrives a minute or more after the events of its
  minute;
- **failures**: about 3% of batch tasks fail in PENDING (CannotPullContainerError) and go to STOPPED; about 6% of CI
  runs fail their tests;
- **names in only one place**: the instance an EBS notification concerns is only in `resources`; an RDS event names
  its DB by its identifier only, and its status is not a field (the EventID and Message say what happened); a node's
  instance is in its Kubernetes Node's `spec.providerID` and nowhere else on the Kubernetes side.

Not here, on purpose: nothing is planted to trip up a drafter. **Every identity is unique**: an instance id, a volume
id, a task id, a pod's name and uid, a node's, a CI run, an alert's fingerprint, a page and an incident are each never
given to a second object. **No field is missing at random**: every CloudTrail record has `userIdentity.arn`, every
RDS event its `SourceArn`, every ECS task event its `group`.

`check_streams.py` checks it: for every object no second owner (an instance in two accounts, a volume attached to a
second instance) and no second creation; no line stamped later than it was printed; no object going on after its
lifecycle ended (an instance after terminated, a volume after deleted, a task after STOPPED, a pod after DELETED, ...);
a metric series' minute delivered once; and, with the Kubernetes stream beside the EC2 one, every instance launched is
a node of the cluster. It counts each state's completions and the metric series and their points:

```sh
python3 world.py live --every 2 | python3 check_streams.py stamp > world.tsv     # each line with when it came
python3 check_streams.py world.tsv k8s.jsonl ...                                 # exits 1 on a fault
```

## Changes from the earlier simulators

**One world** (2026-12-01). The four AWS streams were fleets of their own, random, sharing nothing with the world
(EC2 instances launched, stopped, rebooted, resized and terminated by people at random; EBS volumes attached to them;
ECS tasks of four services; RDS instances created and deleted); the world's own orders database was printed by no
stream. They are now views of the world: the cluster's nodes are the EC2 instances, their root volumes the EBS
volumes, the batch jobs the ECS tasks, the orders database the RDS instance, each with its CloudWatch metrics; the
database is part of the queueing model (its latency drives the api's and checkout's, through their connection pools);
the services print their own metrics, the pods their usage, the helpdesk its views' counts; and one quantity is kept
hidden. What went with the fleets: their options (`--size`, `--expected`, `--ec2`, `--speed 60` and `--backfill 6h`
by default; the world's streams' options apply), the people's stops, starts, reboots and resizes, failed volume
creates, RDS's creations, modifications and deletions, and `dbiResourceId`. A dependency-outage now makes every query
40 to 140 ms slower (it was a 250 to 700 ms wait added to each request, with a 3% error share by fiat): its errors now
come from the pools' give-ups.

Earlier, these replaced the blind-test simulators, which set traps on purpose: an EC2 instance id reused in a second
account, an RDS identifier reused after a deletion, 3% of CloudTrail records without `userIdentity.arn` (and of RDS
events without `SourceArn`, of ECS task events without `group`), and the simulated clock stamped onto events (at
`--speed 60`, 20 days in the future after 8 hours).
