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
