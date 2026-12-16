# Questions answered from arXiv, run as a control system

The papers domain of [docs/proposals/research-as-control.md](../../docs/proposals/research-as-control.md). The owner
asks questions that the literature can answer and names their competing answers (hypotheses), the unlikely ones
included. The system then goes and gets the evidence itself: it searches arXiv, screens what it finds, has a small AI
read each abstract against the question's hypotheses, and ranks them the ACH way (Heuer's Analysis of Competing
Hypotheses, the arithmetic of [examples/crab-kb](../crab-kb/README.md)). It stops when a question's leading answer is
far enough ahead of the runner-up (the question's setpoint), or when it has nothing left to search.

A question is a stock of uncertainty. What is measured for each question is its **margin**: the runner-up's
inconsistency minus the leader's. The setpoint is the margin you would need before acting on the answer.

## The questions

`questions.json` is the owner's: each question has its words, its subject as an arXiv search clause (`core`), a
setpoint (a margin of 3 for all of them here), the words a paper must hold some of to be worth reading (`screen`), and
3 to 5 hypotheses, each with one or two short search terms.

| Question | Hypotheses |
|---|---|
| `cot-small`: does chain-of-thought prompting help small models (under ~10B) on math word problems? | helps; needs-scale (only past a size); needs-training (only once fine-tuned or distilled on reasoning); no-effect; hurts |
| `long-context`: which way of extending context past the training length holds up best? | rope-scaling (PI, NTK, YaRN); alibi; nope (no positional encoding); retrieval; none-holds |
| `grokking-wd`: does grokking need weight decay? | needs-wd; any-reg (any regularization); no-reg (long training alone); artifact (not a real phase) |
| `kan-vs-mlp`: do KANs beat MLPs at equal parameters? | generally; symbolic-only (only on symbolic or smooth functions); no; interpretability (only that) |
| `moe-benefit`: is mixture-of-experts' benefit more parameters at the same compute, or specialization? | parameters; specialization; both; neither (a tuned dense model matches it) |
| `icl-gd`: do transformers learn in context by implicitly running gradient descent? | yes; toy-only (only small transformers on regression); other-algorithm; no-learning (task recognition only) |
| `dropout-llm`: does dropout help LLM pretraining? | helps; hurts (single-epoch: turn it off); repeated-data (only when data repeats); finetune-only |

## The parts

Everything is folded from events (invariant 10).

| Materialization | One item is | Key | Made by (rung) |
|---|---|---|---|
| `question` | a question, its setpoint, its ACH matrix and ranking (`ach`), its verdict | question | the owner (declared), `declare` (program) |
| `hypothesis` | one competing answer, its inconsistency and whether it leads (read from its question) | question, hypothesis | the owner |
| `lead` | one search: a hypothesis's term within the question's subject, one page of results; its value | question, terms | a fold of the hypothesis's terms (one lead per term); `deepen` (rule) asks for the next page |
| `doc` | a paper a search found for a question: its abstract, its screen, what the reader made of it | `doc/QUESTION/ARXIV-ID` | `arxiv-search` (program) |
| `cell` | one paper rated against one hypothesis, CC to II or NA, with the exact quote it rests on; the second reader's rating beside it | question, hypothesis, paper (read from the event's item, `doc/QUESTION/PAPER`, never from what the reader echoes) | `read-paper` (narrow AI); `check-paper` (narrow AI) |
| `source` | arXiv's API, up or down | `source/arxiv` | `check-arxiv` (program) |

**The ACH arithmetic is a fold**, not a program: `ach.py` is the model's own fold function (`functions: [ach.py]`).
Each `cell.rated` folds into its question's `ach` field, which works out each hypothesis's inconsistency (1 for I, 2
for II, over the diagnostic papers only: a paper rated alike for every hypothesis does not count), the leader (least
inconsistency), the runner-up and the margin. Consistency is never added up.

**The verdict is the question's state**, computed in the model from its fields:

| State | When |
|---|---|
| `asked` | no lead made yet |
| `researching` | under its setpoint, with papers to screen or read, or searches left |
| `blocked` | under its setpoint, only searches left, and arXiv not answering |
| `starved` | under its setpoint with nothing left at this depth: the lead supply goes a page deeper |
| `answered` | the margin at the setpoint or over, with at least `min-relevant` (8) papers bearing on it, and the leader rated (not NA) against at least `min-coverage` (half) of them |
| `contested` | nothing left to search, and two hypotheses within the setpoint, or a leader too little tested: the owner's |
| `absent` | nothing left to search, and no paper bore on it |

**What is still open** is counted on the question from its leads' and papers' own state changes (`emit: {state:
transitions}`): `leads_open` (made less searched), and `docs_open` = papers seen less papers closed (screened out,
read, or dead).

**The value of a lead** (`lead.value`, computed): 2 for a term of the leader's or the runner-up's (or any, before a
leader), 1 for the rest, over (margin + 0.5), less for a deeper page. The search takes the lead of highest value
first, and takes nothing for a question that is no longer researching: a question settles before every lead is used,
and that is the point.

## The loops

| Loop | Measures (sensor) | Holds | Acts (rung) |
|---|---|---|---|
| Settle | `questions-unsettled`: questions researching or blocked (SQL, every 5 s) | 0 | `search` (program) makes the lead of highest value, one per fresh reading (at most one every 5 s: arXiv asks for 3 s); `read-paper` (narrow AI) reads the screened papers, those of the neediest question first |
| Lead supply | `questions-starved` | 0 | `deepen` (rule): every search of the question that holds more goes a page deeper; after `max-depth` (2) the question is contested or absent |
| Screening | `papers-unscreened` | 0 | `screen` (program): the question's screening words in the title and abstract; fewer than `min-hits` (2) and it is never read (no AI call) |
| Spend | `reader-spend`: what the AI blocks spent over the last day | ≤ $3 | the readers take nothing new while it is off (`faults: {healthy: goal.spend}` on their `takes:`); behind it, ergostat's own `budget:` ($4 a day, 5 cents a run) |
| Calibration | `reader-disagreement`: of the cells both readers rated, the share where they disagree on what ranks (I or II, or not) | ≤ 20% | `check-paper` (narrow AI, a larger model) rates a tenth of the rated papers again (arXiv ids ending in 0); when they disagree too often, `owner-review` (person) looks at the cells and the reader's prompt |
| Source health | `arxiv-up` | (a fault) | `check-arxiv` asks arXiv live every 3 min; while it is down the search takes nothing (a failed search spends no attempt) and the questions that only have searches left are `blocked` |

## The programs: one thing each

| Program | What it does | Run |
|---|---|---|
| `bin/declare` | prints the owner's questions and hypotheses (`questions.json`) as events, once each time the file changes | every 10 min |
| `bin/arxiv-search` | one lead: its arXiv search, one page (8 papers), each paper's title and abstract as `doc.found`, then `lead.searched` | per lead |
| `bin/screen` | one paper: how many of its question's screening words its title and abstract hold | per paper |
| `bin/arxiv-up` | whether arXiv's API answers now (live) | every 3 min |
| `bin/fetch` | one HTTP GET through a cache in `data/http-cache` (a day), User-Agent `ergostat-example` | used by the two above |

The two readers are `ai` blocks with no tools: `prompts/read-paper.md` (haiku) and `prompts/check-paper.md` (sonnet).
Each gets one paper and one question's hypotheses, and prints one `cell.rated` line per hypothesis (rating and exact
quote) and a `doc.read` (relevant or not, and the finding in a line).

## Running it

Needs `jq` and VictoriaMetrics, and `claude` for the readers. Its own state folder and VictoriaMetrics, never the
ones you use:

```sh
victoria-metrics -storageDataPath=/tmp/arxiv-vm -retentionPeriod=100y -httpListenAddr=127.0.0.1:18941 &
export ERGOSTAT_HOME=/tmp/arxiv-home ERGOSTAT_METRICS_URL=http://127.0.0.1:18941
cd examples/arxiv-research && ergostat check && ergostat run --port 8981
ergostat item --materialization question          # the verdicts
ergostat item cot-small                           # one question: its matrix, leader and margin
ergostat item --materialization cell              # every rating, with its quote
ergostat run --stop
```

Add a question by adding it to `questions.json`: `declare` picks it up within 10 minutes and its leads are made by
the fold.

## What a run showed

Run on 2026-12-15, three times. Run 1 from a cold cache (71 arXiv searches, about 15 minutes to settle); I changed the
model while it ran, which made its open-paper counts drift (below), so the model was fixed and run again from an
empty record on the warm cache: run 2 was stopped early (a reader bug, below), and **run 3 is the clean run** the
numbers here come from: 74 searches, 449 papers found, 87 screened out (never read), 321 read by the haiku reader
(173 bore on their question, 127 did not, 21 also checked by the second reader). It settled in about 8 minutes of
searching and reading; every goal met at the end.

| Question | Verdict | Leader | Runner-up | Margin / setpoint | Relevant papers | Searches | Reads | AI cost |
|---|---|---|---|---|---|---|---|---|
| `cot-small` | answered | needs-training | helps | 3 / 3 | 12 | 8 | 48 | $0.14 |
| `grokking-wd` | answered | any-reg | no-reg | 6 / 3 | 12 | 6 | 12 | $0.06 |
| `kan-vs-mlp` | answered | symbolic-only | no | 3 / 3 | 24 | 8 | 34 | $0.15 |
| `moe-benefit` | answered | both | specialization | 3 / 3 | 34 | 10 | 56 | $0.16 |
| `icl-gd` | answered | toy-only | other-algorithm | 3 / 3 | 49 | 14 | 67 | $0.27 |
| `long-context` | contested | retrieval (rated on only 13 of 57 papers) | nope | 3 / 3 | 57 | 16 | 73 | $0.33 |
| `dropout-llm` | contested | repeated-data | helps, hurts (tied) | 2 / 3 | 6 | 12 | 31 | $0.07 |

The evidence behind each (the quotes are the reader's, copied from the abstracts):

- **cot-small: small models gain from chain of thought once trained on reasoning traces, not from prompting alone.**
  Against *helps*: 2201.11903 (Wei et al., *Chain-of-Thought Prompting Elicits Reasoning in Large Language Models*):
  "such reasoning abilities emerge naturally in sufficiently large language models"; 2212.08410 (*Teaching Small
  Language Models to Reason*): "these reasoning capabilities only appear to emerge in models with a size of over 100
  billion parameters"; 2212.00193 (*Distilling Reasoning Capabilities into Smaller Language Models*): "the success of
  the CoT approach is fundamentally tied to the model size"; 2409.12393 (*Small Language Models are Equation
  Reasoners*): "this success does not generalize to small language model (sLM) like T5". For *needs-training*: the
  distillation papers (2212.08410, 2401.11864, 2604.15701). Against it, one: 2505.14852 (*EasyMath*), "chain-of-thought
  adds modest gains" in zero-shot small models. Thin where it matters: the evidence is mostly 2022-23 models (T5,
  GPT-2 scale); recent small instruction-tuned models were trained on reasoning traces, which is the leader's point
  but blurs the question.
- **grokking-wd: any regularization can bring grokking; weight decay is one of several.** 2506.05718 (*Grokking Beyond
  the Euclidean Norm*): grokking "induced by explicit or implicit regularization"; 2607.11666 (*How to Tame Grokking*):
  a non-weight-decay regularizer "consistently alters grokking dynamics"; 2603.25009 (*A Systematic Empirical Study of
  Grokking*): "weight decay is the dominant control parameter" (I against *no-reg*); 2501.04697 (*Grokking at the Edge
  of Numerical Stability*) groks without regularization once Softmax Collapse is mitigated (II against *needs-wd*, C
  for *no-reg*). The runner-up *no-reg* has real support (2501.04697, 2505.11411); the margin of 6 rests on 12 papers.
- **kan-vs-mlp: KANs beat MLPs only on symbolic or smooth functions.** 2407.11075 (*KANs: A Critical Assessment of
  Claims*): "consistently underperforming in machine learning, computer vision, and natural language processing
  benchmarks" (II against *generally*); 2408.07906 (*KAN versus MLP on Irregular or Noisy Functions*): "KAN does not
  always perform best"; 2602.09988: "generally outperformed by standard MLPs". **Thin:** the runner-up *no* (MLPs match
  or beat KANs at equal parameters) lost its points mostly to application papers (time series, federated learning,
  pumps) that report KAN wins without controlling the parameter count, and the reader counted them like controlled
  comparisons. The fair-comparison paper the leads aimed at (Yu et al., *KAN or MLP: A Fairer Comparison*) was never
  found by the searches. I would read this as "symbolic-only or no", not settled between them.
- **moe-benefit: both parameters and specialization matter.** The runner-up *specialization* is hit by the
  random-routing evidence: 2402.13089 (*Towards an empirical understanding of MoE design choices*): "learned routing may
  not be essential"; 2603.02227: "limited benefit over random gates"; 2606.28516: "Random routing, learned routing, and
  three different router architectures produce nearly identical performance"; 2601.03425 (*The Illusion of
  Specialization*): "far less pervasive than commonly believed". Those same quotes were also rated I against *both*, so
  *both* leads mainly because *parameters* collected more I's elsewhere. On the abstracts, *parameters* (routing
  matters little) is at least as well supported; run 1 called this question contested and run 2 had *parameters*
  leading. Not a stable answer.
- **icl-gd: the gradient-descent account holds for small transformers on toy regression, not shown for large LMs.**
  2211.15661, 2212.07677 (*Transformers learn in-context by gradient descent*) and 2307.03576 show it in linear-regression
  transformers; 2310.17086: in-context regression converges like "Iterative Newton's Method, both exponentially faster
  than GD" (I against *yes*); 2305.09731 (*What In-Context Learning "Learns" In-Context*) separates task recognition from
  task learning. Runs 1 and 3 agree on the leader. Some cells are wrong (2411.11465, which challenges the GD account
  even in toys, was rated I against *toy-only*).
- **long-context: contested.** *retrieval* has the least inconsistency only because it was rated on 13 of the 57
  papers (most are about RoPE scaling and say nothing of retrieval): the coverage rule (`min-coverage`) refuses to let
  an untested hypothesis win, so it is the owner's. On the abstracts, RoPE interpolation and scaling (2306.15595
  *Positional Interpolation*, 2402.13753 *LongRoPE*, 2308.10882 *Giraffe*: "linear scaling is the best method for
  extending context length") is the best-supported answer; run 1, without the coverage rule, answered *retrieval*.
- **dropout-llm: contested.** 2505.24788 (*Drop Dropout on Single-Epoch Language Model Pretraining*): performance
  "improves when dropout is not applied" (II against *helps*); 2305.13230 (*To Repeat or Not To Repeat*) supports
  dropout when data repeats. Both *hurts* and *repeated-data* are probably true together: the hypotheses were not
  exclusive (my fault in `questions.json`), and only 6 papers bore on it.

**What it cost.** Run 3: $0.58 for 321 haiku reads ($0.0018 a read) and $0.60 for 21 sonnet checks ($0.03 a check).
All three runs: $1.45 haiku (807 reads) and $1.82 sonnet (62 checks), **$3.27 in all**. arXiv was asked 71 times cold,
plus a handful of new searches in the later runs and the health checks; everything else came from the cache.

**The second reader.** Of the 77 cells both readers rated in run 3, they agreed on what ranks (I or II, or not) on 63
(disagreement 0.18, under the 0.2 setpoint) and on the exact rating on 45. Disagreements are mostly I against N on
papers that bear on a hypothesis only by implication.

**The screen** passed over 87 of 449 papers (19%) with no AI call. The reader itself found 127 of the 300 it read did
not bear on their question: the searches are wide, and a stricter screen would save about 40% of the reads.

## What did not work, and gaps in ergostat

- **A lease's start is not published as a state transition.** `emit: {state: transitions}` publishes `leased → X` when
  a lease ends but nothing when an item enters `leased`, so a count of open items folded from transitions drifts
  whenever a block takes items from a state the count treats as closed (the second reader takes `rated` papers). Worked
  around: open papers are counted as seen minus closed.
- **Changing the model while it runs** refolds the materializations and publishes no transitions for what changed, so
  counters folded from transitions drift (run 1 ended with -2 open papers on three questions). Run 3 was not edited
  until its last minute (the fix above, which refolds the question from the record and is exact).
- **An agent's `at-once` defaults to 1**, which held a pool of 5 readers to one at a time; `check` says so only as a
  note (`agent-over-capacity`). Set on each agent here.
- **The reader echoed key fields wrongly once:** haiku wrote the question's words where its id belonged, making a stray
  `question` item (run 2). The cell's key is now read from the event's item, and the reader says only the hypothesis
  and the rating.
- A paper found again by a second search while leased has its computed state recomputed over `leased` (harmless here).
- `ergostat item --json -n N` returns at most 500 items a page; the reports read cells from the events instead.
- **ACH with an AI reader** counts a weak application paper like a controlled comparison (kan-vs-mlp). A credibility per
  paper (a controlled comparison, a survey, an application) is the next fact to give it; so is a lead from the
  diagnostic papers' own titles, since the searches missed some of the papers the questions turn on.
- Not built from the design: the freshness loop (reopen answered questions as new papers arrive), and lead proposals by
  an AI. The questions file is the owner's; the hypotheses for `dropout-llm` should be made exclusive.
