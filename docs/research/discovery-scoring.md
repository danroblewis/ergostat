# Does the structure finder find the hidden connection-pool queue?

> **Status: MEASURED, 2026-12-01.** Two live runs of examples/aws-sim through ergostat (AI off, `discover: true`, in
> the container), one with a dependency-outage and one without, and the finder's searches run again offline with
> cheap changes. The script: `scripts/discovery_score.py` (its docstring says how to run it). One code change came out
> of it (section 5), committed separately with its tests.
>
> **Re-scored, 2026-12-01, after the cheap changes (section 7):** each system searched on its own, the cap it finds
> recorded, more asked of a flow than its gain, the model's own series no longer free series. Two more pairs of live
> runs. **Still 0 of 2**: no hidden stock, and the one limit proposed was not the pool's. But every search now fits its
> budget (1 to 26 s, none cut off, against 3 of 5 cut off before), no flow pairs the two services, and the control's
> false driver is gone. One false finding remains in the control: a flow from checkout's in-flight to its queued
> requests, which conserves. The next step, the queue behind a cap, is section 8.
>
> **A fast loop, 2026-12-01 (section 9):** one outage run and one control run recorded once (every reading, and the
> record), and scoring made a replay: the finder's searches rebuilt offline from the recording exactly as live (every
> live request reproduced step for step), in parallel, scored against the world. **28 searches in 15 to 50 s**, not two
> 56-minute live runs. On it: **still 0 of 2**. Our wrapping is not what loses the pool: sdlab's own entry point and
> defaults find no hidden stock on the same levels either, and with all six stocks in one search (as sdlab takes a
> system) they find 4 cross-service flows in the outage and 4 in the control. But the wrapping does lose hidden stocks
> of the kind kalman_lna is good at: on a synthetic a → H → b, the boundary ergostat declares (A's outflow and B's
> inflow to outside) blocks H in 4 of 4 seeds where sdlab's default finds it in 2. One more leak of the model's own
> quantity as a free series was found and closed (the pool's idle connections "drove" its used ones: 7 false
> findings, now 0). aws-sim emits no event that bears on the pool, so events cannot help here; for models whose flows
> are counted from items, a mass balance now proposes the stock between two counted flows with its exact level. The
> queue behind a cap (step 4) was probed, not built: the capped Little's law on printed series finds the api's queue's
> timing with no false steps (r = 0.51 at 10 s steps; 0.98 on the world's minutes).

## 0. In short (before the changes)

**No.** In neither run, and in none of the changes tried, did the structure finder (SPEC §12e, *Discovery*: sdlab's
kalman_lna, vendored) report a stock nobody measures between the pools' printed neighbours. Recall for the hidden
quantity is **0 of 2** (`api-pool-waiting`, `checkout-pool-waiting`), in 4 completed live searches, 3 searches that
ran past their budget, and 16 searches run again offline. What it did find, in the outage run, was the pool's printed
mechanism: the api's connections in use moving with RDS's read latency (a driver, gain 349), which is true but is
what the model could already be told, not the queue. In the control run it recorded one false finding live (the api's
queued requests "driven by" its own p95), and with a longer budget both runs report strong flows between the two
services' stocks (gains up to 919) that are co-movement, not anything conserved moving between them.

The reasons, in order of weight: the pool's queue is **not the shape of hidden stock the finder can propose** (a
conserved A → H → B between two measured stocks); the filter that proposes hidden stocks **runs only on four stocks or
fewer, or on uneven readings**; with six stocks the searches that saw the whole outage **ran past their 100 s budget
and recorded nothing**; and the answer's `hidden` list **dropped every hidden stock found by kalman_lna's later
stages** (fixed, section 5: it would have hidden any success).

## 1. What was run

- **The world.** examples/aws-sim's `world.py`, `rds_stream.py` and `lb_stream.py` with `--metrics`, collectors with
  `metrics: true`, at `--speed 6` (a simulated minute every 10 real seconds), **seed 4**, its `.world.json` written so
  that the outage falls at 10:00 UTC on a weekday of the world's calendar, 25 real minutes after the start. Seed 4's
  outage adds 120 ms to every query for 59 simulated minutes; the api's pools are full and queries wait for 52
  simulated minutes (up to 223 waiting), checkout's for 12 (up to 36). **Seed 6, the example's default, never fills
  a pool**: its outage adds 71 ms for 22 minutes and the api's pools peak at 36 of 48 connections, so the hidden
  quantity stays 0 (seeds 4 and 11 fill them; 6 and 7 do not, at any hour tried). A run scored on seed 6 has nothing
  to find.
- **The control**: the same world, the same start, `--scenario none`.
- **The model** (`scripts/discovery_score.py`, `model()`): no AI (`ai: false`), `discover: true`, `discover-every:
  5m`, `discover-after: 20`, `discover-points: 240`, `discover-most: 8`, `discover-free: 4`, `discover-budget: 100s`
  (the default). Six stocks, the pools' printed neighbours, each read every 10 s by a PromQL sensor on the labelled
  metrics: `api-` and `checkout-connections-used` (`sum(db_client_connections_usage{service=..,state="used"})`),
  `-requests-queued` (`http_server_queued_requests`) and `-requests-in-flight` (`http_server_active_requests`); each
  with an outside inflow and outflow (unmeasured) and nothing between them, so the boundary is declared on both sides
  and whatever the finder puts between them is what the model lacks. The free series are the 46 the three feeds write
  (RDS latency, connections and CPU, the load balancer's p95 and 5xx, ...).
- **The finder's command** (`discover-search`) is the script's `search`: the vendored search unchanged, run in process,
  keeping each request and answer and the hidden stocks' filtered levels (`inferred_levels`, which run.py leaves out),
  so the score could compare levels. It was never needed: no search proposed a hidden stock.
- **Run length**: 56 minutes each, side by side in two containers (4 CPUs each).
- **The truth**: the world replayed from its `.world.json` (`World` as `tests/test_world_streams.py` drives it), each
  pool's mean waiting each simulated minute, put on each search's grid. Read only by `score`, never given to a search.

## 2. The numbers

**When it searched.** A search needs 80% of its 240 steps read for some stock (`COVERED`), so the first came at 32
minutes, not after 50 steps; then one every 5 minutes. Each window of 240 steps of 10 s (40 minutes) from 34 minutes on
held the whole outage (50 to 52 steps with the api's pool waiting).

| Search (minute) | Outage run | Control run |
|---|---|---|
| 34 | 6 stocks, 4 free series, 12.8 s; filter ("uneven" readings); **no hidden**. Found: api-connections-used's inflow ← `aws_rds_read_latency_average` (gain 349), checkout-requests-queued's inflow ← the same (gain 3.9) | 6 stocks, no free series past the noise band, 3.7 s; nothing found |
| 39 | 2 free series, 16.0 s; **no hidden**. The drivers gone; found: a persistent drift of api-requests-queued and of checkout-requests-queued | 1 free series, 2.0 s; found: api-requests-queued's inflow ← the api's p95 at the load balancer (gain 15.6) |
| 44, 49, 54 | **past the 100 s budget: nothing recorded** | **past the 100 s budget: nothing recorded** |

The same three requests searched again with a 600 s budget took 143 to 229 s each, and found no hidden stock; what
they report instead is flows between the two services' stocks: in the outage run `api-connections-used →
checkout-connections-used` (gains 801, 198, 0) and `checkout-requests-in-flight → api-requests-queued` (67); in the
control run `api-requests-in-flight → checkout-requests-in-flight` (157, 866) and others up to 919. Nothing is
conserved between two services' connections or requests: these are the shared load and the shared database moving
both, which a flow between them fits well.

**Levels.** There is no hidden level to compare. For scale, the printed neighbours themselves already correlate with
the true api waiting over the first outage window: connections used r = 0.88, requests in flight 0.88, RDS latency
0.87 (queued requests 0.51). One outage in a window makes everything that moves with it correlate; a hidden stock's
level would have to beat about 0.9 to add anything, and its timing (zero until the pool is full) is what would tell it
apart.

**Precision and recall, in plain words.**
- The hidden queue: found **0 times in 2 pools** (recall 0). No search in either run said "a stock nobody measures"
  anywhere, so it made no false hidden-stock claim either.
- Everything recorded live: the outage run recorded 4 findings, of which 1 is a true causal relation (latency drives
  the connections in use, the queue's outflow side) and none is the queue; the 2 drifts on queued requests are the
  outage's unexplained residual, put on a stock next to the right one. The control run recorded 1 finding, and it is
  false (an effect, the p95, read as the cause of queued requests).
- With the budget the searches needed, both runs fill with strong cross-service flows that are not there: the
  control run's are as strong as the outage run's. A finding's gain says the data fit it, not that it is conserved.

## 3. The cheap changes, searched again (offline, the kept requests)

| Change | Outage | Control |
|---|---|---|
| The api's three stocks only (four or fewer: the filter's own test runs) | no hidden, nothing (the filter ran: gross errors read; offline on one-minute steps it fitted no flow at all, 0 atoms) | nothing |
| The api's connections used and requests in flight only | no hidden, nothing | nothing |
| The api's three, no boundary | no hidden, nothing | a flow api-requests-queued → api-requests-in-flight (gain 258): false |
| The api's two, no boundary | nothing | nothing |
| All six, no boundary | flows from checkout-requests-in-flight to the api's queued and in-flight (144, 182): false | flows between the services' in-flight requests (950, 899): false |
| Free series: the window's own, as chosen | (above) | (above) |

The same with the world's numbers at one-minute steps offline (no ergostat between, `World` driven directly, seed 4,
240 minutes around the outage): six stocks with RDS latency and the request rates as inputs gave no hidden stock;
the base strategy's capacity search found the pools' limit itself, `api-connections-used`'s inflow `min(48,
ceil(read_ms / 2.39)) - level` (48 the pools' size), but ergostat drops it (section 4, 5).

**The method works on its own kind of hidden stock.** On a record made for it (a → H → b with counting noise, 240
steps, a and b measured, H's delay about 7 steps) it finds H (the flows a → a~b → b) and H's filtered level
correlates with the true one at r = 0.97, lag 0 (seeds 2 and 3; seed 1 reads as a move each way between a and b).

## 4. Why it fails here

1. **The queue is not an A → H → B.** kalman_lna's hidden stock (`hidden.py`, its later stages `hidden_transit`,
   `rows.py`) takes what one measured stock loses and passes it, delayed, to another. The pool's queue is fed by an
   arrival rate (requests × queries a request: an input, nobody's outflow) and drains into connections whose number
   in use is Little's law at that moment (queries × latency, capped at the pool's size), not a stock that accumulates
   what the queue releases. It is zero until the pool is full: a threshold, not the proportional flows the finder
   fits. No pair of printed stocks has the one losing what the other later gains, so there is nothing for it to put
   between them. The reference model says as much: `api-pool-waiting`'s flows run from outside and to outside.
2. **The filter's gate.** Hidden stocks are proposed only inside the Kalman filter, which kalman_lna runs on uneven
   readings, or on four stocks or fewer with a measurement error or gross errors; six evenly read stocks go to the
   base strategy, which never proposes one. Live, the readings were uneven (a missed step now and then), so the
   filter did run on the first two searches; the reruns on even windows did not.
3. **The budget.** Six stocks over a window holding the outage took 143 to 229 s; at the default 100 s, three of the
   five searches in each run were stopped and recorded nothing. The outage is in exactly the windows that ran out.
4. **The capacity it does find is dropped.** The capacity search writes the pool's limit as an expression
   (`min(48, ceil(read_ms / k)) - level`); ergostat reads which inputs a flow reads from its `stock` and `terms` only,
   so an expression's flow reads nothing, gets no gain, and is neither a driver nor a flow finding. That limit is the
   one thing the finder said that stands for the queue (the queue is what forms above it).
5. **The answer's hidden list** (fixed, section 5).
6. **Not the cause**: too few steps (the windows held 50 to 52 waiting steps, the synthetic case finds H in 240), nor
   the gain threshold (no hidden candidate reached a gain to judge), nor the free series (with none, nothing changes).
   No threshold was tuned for this case.

## 5. Changed (committed separately, with tests)

The vendored search's answer (`library/templates/modelling/discover/run.py`) took its `hidden` list from kalman_lna's
own `hidden` key, which its later stages (`hidden_transit`, `rows.py`) leave empty while putting the hidden stock on
the flows and in `inferred_levels`. On the synthetic a → H → b it answered `hidden: []` with flows `a → a~b → b`, and
`findings()` dropped those flows (one end not a searched stock): **the finder could never have recorded a hidden stock
found that way**. run.py now names every flow end or filtered level that is neither a searched stock nor an input
(`hidden_of`), and `findings()` takes a hidden stock's two ends from its flows when its name is not `a~b`.
(`tests/test_discovery_search.py`: the pure function, and the real search on a → H → b; `tests/test_discovery.py`: a
hidden stock named otherwise.) It changes nothing in this scoring: no search here proposed one.

## 6. What would make it work (not built)

- **A queue behind a cap, as a hypothesis of its own.** What the data show is an inflow clipped by a limit (the
  capacity search already finds `min(48, latency / k)`); the excess that is clipped off is what waits. A candidate
  "the clipped excess accumulates in a stock nobody measures, drained when below the cap and by giving up" is exactly
  the pool, and would be fitted on the same filter. That is an sdlab strategy change, copied in again (VENDORED.md).
- **Surface the cap ergostat drops** (section 4.4): read an expression's names as what it reads, so a capacity finding
  is recorded ("api-connections-used is held at 48 while latency rises") with its gain. Cheap, ergostat's side.
- **Search per service, four stocks or fewer**, so the filter (and its hidden-stock search) runs and the search fits
  the budget; the cross-service flows that fill both runs would also go. `discover-most: 4` alone is not it: it takes
  the four worst explained, which mixes the services.
- **A budget that fits the window, or a smaller window**: six stocks at 240 steps need about 200 s here.
- **Precision before more recall**: a flow between two stocks of different units or of two services is co-movement
  more often than transfer; the control run shows the gain alone does not tell them apart. Asking a flow finding to
  hold in a window with no disturbance, or to conserve (the source's loss matching the target's gain), would.
- **The example's default seed**: say in examples/aws-sim's README that seed 6's outage does not fill a pool (the
  hidden quantity is 0 throughout), and name a seed whose does (4).

## 7. After the cheap changes (built, then re-scored)

**What changed** (each committed with its tests; SPEC §12e, *Discovery*):

1. **Each system searched on its own** (`discovery.searches`, `groups`, `turn`). The stocks are grouped by the system
   each is in, the leaves first and the top level last. A search reads at most `discover-most` stocks, now 4 by
   default, so kalman_lna's filter runs. Two systems' stocks are never in one search; they are related only through a
   free series or a flow the model declares between them (an outside side of each search). Scheduling: one run of the
   finder (at most every `discover-every`) makes the searches in turn, starting after the last one the previous run
   made. `discover-budget` is the whole run's: each search gets what is left of it, a later search starts only while
   a quarter of the budget is left, and the rest wait for the next run. The scoring model declares
   `api-service` and `checkout-service` (a system cannot be named `api`: `/api` is the server's).
2. **The cap: "held at a limit"**, a finding kind of its own (`limit`). The search's process (`run.py`, `limits`)
   reads kalman_lna's expression flows with a `min` (its names, `min`, `max`, `ceil`, `abs`, arithmetic, nothing
   else). It says the limit, the steps it binds on, what rises meanwhile, and the gain on its stock. The finding is
   recorded when it pays BIC's price and binds on some steps but not all. The improver reads it and may cite it.
3. **More than a gain.** A flow between two stocks must **conserve**: each stock gains past BIC's price on its own. A
   driver must **hold**: in each half of the window its amounts move in, the same flow (its size refitted there
   positive and within a factor of 4) gains past the price (`discovery.doubt`). The block's log says what was found
   but not recorded, and why. On the earlier control's case (`tests/fixtures/discovery_drivers.json`) the p95 driver
   fails: refitted, it is 14.9 times its size in the first half and -17 times in the second. The outage's latency
   driver holds: the latency does not move before the outage, and in the half that holds it the flow is refitted at
   1.0 and gains 140.
4. **Found by the first re-score**: the model's own stocks came back as free series. A stock read as
   `sum(m{service="checkout"})` left `m{service="checkout",...}` free, so api's stocks were "driven by" checkout's
   queued and active requests (three drivers, gains 110 to 228). Item 1 meant to forbid exactly that. A series any
   PromQL sensor of the model reads (by metric name and equality matchers) is no free series now
   (`discovery.read_by_queries`).
5. examples/aws-sim's README names seed 4 for discovery scoring and says seed 6 never fills a pool.

**Re-scored.** The same world and settings as section 1 (seed 4, the outage at 10:00 UTC, 56 minutes, `discover-every:
5m`, 240 steps, the default budget 100 s, 4 free series), with the two services as systems. Run **a** is after
changes 1 to 3; run **b** adds change 4. Each pair ran side by side in two containers. Every outage window again held
the whole outage (the api's pool waiting on 55 steps, up to 393 waiting; checkout's on 18, up to 69).

| | Before (section 2) | Run a | Run b |
|---|---|---|---|
| Searches (outage + control) | 5 + 5, 6 stocks each | 9 + 10, 3 stocks each | 10 + 10, 3 stocks each |
| Search time | 2 to 16 s; 3 of 5 a run past 100 s | 1 to 20 s; the outage's api searches over the whole outage 81 s, then **2 past 97 s** | **1.0 to 25.6 s, none cut off** |
| Hidden stock (recall, 2 pools) | 0 of 2 | 0 of 2 | **0 of 2** |
| Limits proposed | (dropped) | none | 1, not recorded (below) |
| Outage: recorded | 4: api connections ← RDS read latency (true), checkout queued ← the same, 2 drifts | api queued → api in-flight (conserves: 247 and 93); 3 drivers reading checkout's own series (the leak) | api connections ← RDS **write** latency (gain 114: the outage's latency, true); 3 drifts |
| Control: false structure recorded | 1 (api queued ← its own p95); with a longer budget, cross-service flows up to 919 | 1: checkout in-flight → checkout queued (gain 180; conserves, 20 and 160) | **1**: the same flow (gain 104; 16 and 87), found by 2 searches, then gone; and a drift of checkout's connections |
| Control: free series chosen | 1 (the p95) | none past the noise band | 2 of 10 searches, neither recorded |

**What the numbers say.**

- **The budget is fixed by searching per system.** In run b no search was cut off. Run a's two api searches over the
  outage ran past 97 s with three stocks too, but their free series were checkout's own stocks (change 4). Searched
  offline with 600 s, they took 192 and 194 s and found no hidden stock and no limit.
- **No flow pairs the two services any more**, in either run. That was the control's worst failure before (gains up
  to 919).
- **The control's false driver is gone.** Live, no free series moved with the control's residuals past the noise band
  in run a, and in run b the two chosen were not recorded (gain 0.0). On the earlier control's own data, the halves
  test turns it away.
- **One false finding remains in the control**, in both runs: a flow from checkout's requests in flight to its queued
  requests. The real movement goes the other way: a request waits in the queue, then runs. Both stocks gain from the
  flow (16 and 87 in run b), so it passes the conservation test. The two stocks are coupled for real (requests do move
  between them), and a flow fitted the wrong way round still takes from one and gives to the other. Conservation
  cannot see direction; asking a flow to hold in each half, as a driver must, or to keep its sign under a short lag,
  might.
- **The one limit proposed** (run b, minute 54) was an outflow of the api's connections in use,
  `min(0.32 × connections, 0.31 × free1)`, binding on 64 of 239 steps. Its free series was the load balancer's 5xx
  count, not the pool's 48. It was not recorded: its gain was -95. That gain is measured against the other flows as
  `simulate.Model` runs them, which floors that answer's negative linear inflow (-0.10 × queued, -0.69 × in flight) at
  0. The answer is not a clean model of the pool either way. The tracker's expression, which held the pool's 48 in
  the offline one-minute run (section 3), appeared in no live search. The tracker returns early whenever the filter
  read the data in its own frame (`tracker.revise` on `kalman.reading`, which the first windows had: "uneven",
  "outliers"). Whether it ran and lost on the later windows was not traced.
- **The hidden queue is still not found** (0 of 2). That is the reason in section 4.1: the queue is not an A → H → B.
  Making the filter run (three stocks a search) did not change it.

## 8. The next step (not built): a queue behind a cap

What the data show around the pool is a limit: connections in use held at the pool's size while the latency that
drives them rises. The queue is what the limit holds back. A hypothesis of its own in sdlab's kalman_lna would say
so: "what a capped inflow clips off accumulates in a stock nobody measures, drained into the capped stock when it is
below its cap, and by giving up". What it would take:

- **Where it goes:** a stage after the capacity search (`capsteps.offer` and `restore`) and the tracker, in the vendored
  strategy. It would be copied in from sdlab as VENDORED.md says, never written here alone. It would run wherever a
  `min` flow into a measured stock S wins, with the uncapped arm D (the demand: `a X`, or `ceil(X / a)` less S) and
  the cap C (a constant, or `b Y`).
- **The model:** a hidden state Q ≥ 0 with `Q' = max(0, D − room) − min(Q, room − D) − g Q`, where `room = C − S`. S's
  inflow becomes `min(D + Q, room)`. One number more than the cap: g, the giving up (aws-sim's queries give up after
  2 s, so at 10 s steps g is near 1 and Q is about arrivals × wait).
- **Fitting it:** the filter's state augmented by Q (as `hidden.py` augments it for A → H → B), but Q is nonlinear in
  the regime. That needs an extended or regime-switched update around the cap (the vendored `censored` module, or the
  LNA linearised in each regime), and Q floored at 0.
- **What makes Q observable:** with only S, Q shows only as S held at its cap a little longer than D explains (the
  drain after the cap lifts). With g near 1 that signal is a step or two, too weak at 10 s steps. The printed
  neighbours that see Q are the p95 at the load balancer (the wait) and the 5xx (the give-ups). So a free series must
  be allowed as an **observation** of a hidden stock (`y = a + b Q`, or the give-up flow `g Q`), not only as a driver.
  That is a new kind of input in the request and the answer (`inputs` are drivers only today).
- **Priced and judged** like every hypothesis: BIC against the cap alone. On ergostat's side, a finding kind whose
  ends are (outside, S): today `hidden` needs two measured ends. The scoring then compares Q's filtered level with
  the true waiting (`score`: r, and the timing, zero until the pool is full).
- **Tested first** on a synthetic capped queue (as section 3's A → H → B), then on seed 4's world at one-minute steps
  offline, then live.

Until then, a recorded `limit` on a stock is the finder's best word for the pool. The improver may cite it and propose
the queue itself, as a stock between the cap and outside, judged like any change.

## 9. A fast loop, and what the wrapping, the events and a cap each change (2026-12-01)

### 9.1 Record once, replay in seconds

`scripts/discovery_score.py live` now also records the run once it is over: every reading the project holds in
VictoriaMetrics (`metrics.jsonl`: the stocks' series and the free series) and its record (`state/`: the events and
the item index). `replay` builds, offline, every search one run of the finder would have made every `--every` seconds,
from the recording, through ergostat's own `discovery.searches` and `findings` (the same requests, the same doubts),
runs them in parallel and scores each finding against the world's truth. Recordings live in `.scoring/` (ignored).

- **The recording**: the same world and model as section 7 (seed 4, the outage 25 minutes in, at 10:00 UTC; the
  control without it), 60 minutes each, side by side in two containers: 507 series and 51,440 readings (outage), 408
  and 49,323 (control).
- **Fidelity**: replayed at the live searches' own times, all 12 live requests of the outage run were rebuilt exactly
  (0 of 720 level steps differ in each, the same free series).
- **Speed**: a finder run every 2 minutes from the first full window, 14 windows, 28 searches: **48 s** (outage) and
  **14 s** (control) on the host, 12 at once; one search 1 to 33 s. Every result below is a replay.

How a finding is judged (`judged`): **pool** (a stock nobody measures whose filtered level tracks that service's true
waiting, r at least 0.5, or the pool's cap as a constant), **causal** (the database's latency driving a stock of a
service on it: real, a request's database time is part of its time, but not the queue), **coupling** (queued
requests moving into flight: real), **false** (structure the world lacks), and drifts apart.

| Replay, finder every 2 min | Outage | Control |
|---|---|---|
| Hidden stock (recall, 2 pools) | 0 of 2 | (none to find) |
| Before the fix below | 6 causal; **7 false**, every one a driver reading the pool's idle connections | 1 false |
| After it | 6 causal; 2 false (limits `min(0.65 x connections, 0.17 x in flight)` and the same on queued: no cap the world has); 6 drifts | **1 false**: api's queued requests "driven by" the search service's 5xx count; 2 drifts |

**Fixed (committed, with a test)**: the model reads `db_client_connections_usage{service="api",state="used"}`; the
same metric with `state="idle"` (the pool's size less the stock itself) passed as a free series and "drove" the stock.
A sample of a metric the model reads that agrees with one of its selectors on any of the selector's labels is now a
part of that quantity, never a free series; one that agrees on none (another database's latency) stays free
(`discovery._not_free`).

### 9.2 Is our wrapping the problem?

The vendored kalman_lna is byte for byte sdlab's current one (`diff -r` against the owner's sdlab checkout), so the
question is how it is called. The same recorded levels, searched five ways:

| Same windows (14), same levels | Outage: hidden | Outage: other findings | Control: false | Wall (outage / control) |
|---|---|---|---|---|
| ergostat (per system, declared boundary, free series) | 0 of 2 | 6 causal, 2 false | 1 | 48 / 14 s |
| sdlab's own entry point and defaults, per system (no boundary, no free series) | 0 of 2 | 0 false, 3 drifts | 0 (1 coupling) | 8 / 13 s |
| sdlab's way, all six stocks in one search (as sdlab takes a system) | 0 of 2 | **4 false** cross-service flows | **4 false** cross-service flows | 86 / 126 s (one search up to 125 s) |
| ergostat, no declared boundary | 0 of 2 | 2 causal, 1 false | 0 (1 coupling) | 10 / 13 s |
| ergostat, each same-unit pair's A → outside and outside → B left open (one search a pair) | 0 of 2: one hidden proposed, checkout connections → ? → in flight, its level r = 0.10 with checkout's waiting | 2 causal, 4 false | 0 | 34 / 29 s |

Before ergostat's tests, sdlab's per-system answers held flows into queued requests (from connections and from
requests in flight) that do not conserve; ergostat's tests drop them, as they should.

**On aws-sim, no.** sdlab's own way finds no hidden stock on these levels either, and sdlab's way with the whole
system in one search pairs the two services in the control as much as in the outage. What the original did well is
not lost by our wrapping here; it was never there, because the pool's queue is not the shape it finds (section 4.1).

**In general, yes, one thing.** On the synthetic a → H → b (section 3: counting noise, 240 steps, H's delay about 7
steps), seeds 1 to 4, levels only:

| Boundary given | Seeds where H is found |
|---|---|
| both sides of both stocks declared (what ergostat declares when the model has a → outside and outside → b) | **0 of 4** |
| only the chain's own sides (outside → a, b → outside) | 2 of 4 (seeds 3 and 4: a direct a → b) |
| none (sdlab's default) | 2 of 4 |

A model that lacks H has exactly those two outside flows (what leaves a and what reaches b), and ergostat declares
them; kalman_lna keeps every declared outside side (`boundary.py`, `kept_sides`), so the A → H → B that would replace
them is never allowed. This is a real loss of our integration. Leaving each same-unit pair open (the last row of the
table) recovers it on the synthetic, but on aws-sim it proposed one hidden stock that tracks nothing, recorded because
a hidden stock is recorded with no price (`gain: None`). Not made the default.

### 9.3 Events as evidence

**aws-sim emits no event that bears on the pool.** The recorded feeds' events are `lb.access` (one request in 200,
its fields), `aws.metricstream` and `lb.metrics` (minutes of metrics), `load.minute`, `app.metrics` (a service's
metrics as an agent ships them: the pool's waiting is left out on purpose), `lb.target` (targets registering) and RDS
instance events. No item kind of the world's: nothing moves between states. **What event would**: the pool's own
moves, counted. Per query, an item that waits, is granted a connection, and finishes or gives up; or per pool per
minute, the counts of queries that asked, were granted and gave up (OpenTelemetry's `db.client.connections.timeouts`
and the pool's wait time). With arrivals and grants counted, the queue's level is their running difference: exact, no
search needed.

**Built for models whose flows are counted** (`discovery.counted`, `balances`; committed with tests). The flows a
model counts from items (entering or leaving a state, read from the item index, never the event record) or from a
valve's openings are read in each search's window, step by step. A stock nobody measures between two of them is
proposed by mass balance: A's counted outflow to outside less B's counted inflow from outside, `H = H0 +
cumsum(out_A - in_B)`, when B's arrivals follow it (`in_B = k H` a step before, past BIC's price over a constant), its
start keeps it at or above 0, and it turns over at least 4 times in the window. It is a `hidden` finding with `how:
counted`, the two flows, and its level. On items moving a → h → b with h counted by no stock (`tests/test_discovery.py`)
it finds h, its movement exact (within 0.5 item of the truth's) and its start within 3; b's leavers against a's
arrivals make none. On the synthetic a → H → b with its four flows counted, the running difference correlates with H
at r = 1.000 (its start offset by H's first level). Inside the item world itself, a state no stock counts is already
`check`'s (`materialization-not-chained`), so this is for what the record counts on both sides and holds nowhere.

**Not given to the search.** kalman_lna's declared `input` side takes whichever input prices best, and cannot be
told which series is its own: given a stock's counted inflow and outflow (equal on average), it fixed the inflow at
exactly 1 x the outflow's counts and kept no outflow (`tests/test_discovery_search.py`); on two stocks it took b's
outflow as b's inflow. A side that names its own input is an sdlab change.

### 9.4 The queue behind a cap (probed, not built)

Recall is still 0 of 2, so section 8's hypothesis was probed offline (scratch scripts, not committed). Connections in
use as `min(cap, c x offered rps x latency)`: Little's law under the pool's size, every series printed
(`shop_offered_requests_per_second{service}`, `aws_rds_read_latency_average` and `_write_`, `db_client_connections_max`),
c and the read/write mix fitted by least squares. The clipped excess `max(0, c rps lat - cap)` is the queue's inflow
shape:

| | api: excess > 0 on waiting steps / on other steps | api: r with the true waiting | checkout |
|---|---|---|---|
| The world's own minutes (read latency; c by the median) | 54 of 54 / 1 | **0.977** | r 0.55, 10 of 10 / 45 (its queries write; with a mix, r 0.87 but 3 of 10) |
| The recording, 10 s steps (fitted) | 17 of 54 / **0** | 0.51 (0.68 a step shifted: the latency feed reports late) | 1 of 10 / 2 |

It finds the api's queue's timing with no false step, and its shape on minutes. It needs a product of two free series
(the load and the latency), which no flow form of kalman_lna has: its capacity search reads one series against a
constant load (section 3: `min(48, ceil(read_ms / 2.39))`).

### 9.5 Next

1. **The boundary** (9.2): let a hidden stock replace a declared pair of outside flows of one unit (A's outflow, B's
   inflow): an sdlab change to `kept_sides` (copied in again), or ergostat searching the pair open; either way only
   once a hidden stock is **priced** before it is recorded (today it is recorded with `gain: None`; the pairs run
   recorded one that tracks nothing).
2. **The queue behind a cap** (9.4) as a hypothesis: a capped Little's law, `min(cap, load x time)`, with the load and
   the time free series, the clipped excess a stock nobody measures, drained by giving up. On aws-sim's own minutes
   it is the queue (r 0.98); at 10 s steps it needs the latency's reporting lag read (one step here).
3. **Counted flows into the search** (9.3): an sdlab change, a declared side that names its input.
4. **The control's one false driver** (api's queued requests ← the search service's 5xx count) holds in both halves of
   its window: co-movement on the shared load. A driver from another service's series is the next precision question.
